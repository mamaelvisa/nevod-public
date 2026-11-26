"""Convert an AmneziaWG client config (.conf, the "native format" export of the
AmneziaVPN app) into the two files the farm's NL egress reads:
  nl.uapi   - the UAPI 'set=1' block pushed to amneziawg-go by uapi_push.py
  nl.params - ADDR / ENDPOINT_HOST / ENDPOINT_PORT / DNS / KEEPALIVE for setup_nl.sh
(field-link: /data/field-link/nl/setup_nl.sh, the farm side; the field-link notes
D:/field-link/notes/FIELD_CARD.md).

WHY THIS TOOL EXISTS (28.10-31.10.2026): the farm's NL egress was built from this PC's
own Amnezia key, two clients with one WireGuard key made the PC's tunnel drop 80-120
times an hour. The fix is a SECOND Amnezia user (own key) for the farm. The key must go
from the app to the farm WITHOUT passing through a chat or an agent, so this converter
runs on the operator's side, prints no secret and refuses a config that is the PC's own.

Usage (the operator runs it):
  python -X utf8 scripts/amnezia_conf_to_nl.py D:/field-link/secrets/nl_wg_new.conf
      [--out D:/field-link/secrets/nl_new] [--pc-address 192.0.2.40]
Then copy the two files to the farm and run setup_nl.sh as root (printed at the end).
  python -X utf8 scripts/amnezia_conf_to_nl.py --self-test
"""
import argparse
import base64
import binascii
import hashlib
import io
import os
import sys
import tempfile

PC_ADDRESS = "192.0.2.40"  # this PC's tunnel address (AmneziaVPN, 192.0.2.40): a farm config must differ
AWG_INT_KEYS = ("jc", "jmin", "jmax", "s1", "s2", "s3", "s4")
AWG_RANGE_KEYS = ("h1", "h2", "h3", "h4")
AWG_SIG_KEYS = ("i1", "i2", "i3", "i4", "i5")


def parse_conf(text):
    """-> {'Interface': {lowercase key: value}, 'Peer': {...}}; the first [Peer] only."""
    sections = {}
    cur = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip().capitalize()
            if name == "Peer" and "Peer" in sections:
                cur = {}  # a second peer is ignored
                continue
            cur = sections.setdefault(name, {})
            continue
        if cur is None or "=" not in line:
            continue
        k, v = line.split("=", 1)
        cur[k.strip().lower()] = v.strip()
    return sections


def b64_to_hex(value, what):
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise SystemExit("config error: %s is not valid base64" % what)
    if len(raw) != 32:
        raise SystemExit("config error: %s is %d bytes, expected 32" % (what, len(raw)))
    return raw.hex()


def split_host_port(endpoint):
    if endpoint.startswith("["):  # [v6]:port
        host, _, port = endpoint[1:].partition("]:")
    else:
        host, _, port = endpoint.rpartition(":")
    if not host or not port.isdigit():
        raise SystemExit("config error: Endpoint %r is not host:port" % endpoint)
    return host, port


def first_ipv4(csv):
    for part in csv.split(","):
        part = part.strip().split("/")[0]
        if part.count(".") == 3 and all(p.isdigit() for p in part.split(".")):
            return part
    return ""


def convert(text, pc_address=PC_ADDRESS):
    """-> (uapi_text, params_text, summary dict without secrets). Raises SystemExit on a bad config."""
    sec = parse_conf(text)
    itf, peer = sec.get("Interface", {}), sec.get("Peer", {})
    for k in ("privatekey", "address"):
        if k not in itf:
            raise SystemExit("config error: [Interface] has no %s" % k)
    for k in ("publickey", "endpoint"):
        if k not in peer:
            raise SystemExit("config error: [Peer] has no %s" % k)
    addr = first_ipv4(itf["address"])
    if not addr:
        raise SystemExit("config error: no IPv4 in Address %r" % itf["address"])
    if addr == pc_address:
        raise SystemExit("REFUSED: Address %s is this PC's own tunnel address - this is the PC's config, not a new user "
                         "(two clients with one key is the storm of 26-30.10)" % addr)
    priv = b64_to_hex(itf["privatekey"], "PrivateKey")
    pub = b64_to_hex(peer["publickey"], "PublicKey")
    host, port = split_host_port(peer["endpoint"])
    keepalive = peer.get("persistentkeepalive", "25")
    out = ["set=1", "private_key=" + priv]
    for k in AWG_INT_KEYS:
        if itf.get(k, "") != "":
            out.append("%s=%s" % (k, itf[k]))
    for k in AWG_RANGE_KEYS:
        if itf.get(k, "") != "":
            out.append("%s=%s" % (k, itf[k]))
    for k in AWG_SIG_KEYS:
        if itf.get(k, "") != "":
            out.append("%s=%s" % (k, itf[k]))
    out.append("public_key=" + pub)
    if peer.get("presharedkey"):
        out.append("preshared_key=" + b64_to_hex(peer["presharedkey"], "PresharedKey"))
    out.append("endpoint=%s:%s" % (host, port))
    out.append("persistent_keepalive_interval=" + keepalive)
    allowed = [a.strip() for a in peer.get("allowedips", "0.0.0.0/0, ::/0").split(",") if a.strip()]
    for a in allowed:
        out.append("allowed_ip=" + a)
    uapi = "\n".join(out) + "\n\n"
    dns = first_ipv4(itf.get("dns", "")) or "1.1.1.1"
    params = "ADDR=%s\nENDPOINT_HOST=%s\nENDPOINT_PORT=%s\nDNS=%s\nKEEPALIVE=%s\n" % (addr, host, port, dns, keepalive)
    summary = {
        "address": addr,
        "endpoint": "%s:%s" % (host, port),
        "private_key_fingerprint": hashlib.sha256(bytes.fromhex(priv)).hexdigest()[:8],
        "server_public_key_fingerprint": hashlib.sha256(bytes.fromhex(pub)).hexdigest()[:8],
        "psk": bool(peer.get("presharedkey")),
        "awg_fields": [k for k in AWG_INT_KEYS + AWG_RANGE_KEYS + AWG_SIG_KEYS if itf.get(k, "") != ""],
    }
    return uapi, params, summary


def write_private(path, text):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("conf", nargs="?", help="AmneziaWG native .conf of the NEW user")
    ap.add_argument("--out", default=r"D:\field-link\secrets\nl_new")
    ap.add_argument("--pc-address", default=PC_ADDRESS)
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    if not a.conf:
        ap.error("the .conf path is required")
    text = io.open(a.conf, encoding="utf-8-sig").read()
    uapi, params, s = convert(text, a.pc_address)
    os.makedirs(a.out, exist_ok=True)
    write_private(os.path.join(a.out, "nl.uapi"), uapi)
    write_private(os.path.join(a.out, "nl.params"), params)
    print("OK: wrote nl.uapi and nl.params to %s (no secret is printed)" % a.out)
    print("  client address %s (this PC uses %s), endpoint %s" % (s["address"], a.pc_address, s["endpoint"]))
    print("  client key fingerprint %s, server key fingerprint %s, preshared key: %s" % (
        s["private_key_fingerprint"], s["server_public_key_fingerprint"], "yes" if s["psk"] else "no"))
    print("  amnezia fields carried: " + ",".join(s["awg_fields"]))
    print("NEXT (operator): copy the two files to the farm, then run setup_nl.sh as root:")
    print("  scp %s %s worker@192.0.2.40:/data/field-link/nl/" % (os.path.join(a.out, "nl.uapi"), os.path.join(a.out, "nl.params")))
    print("  ssh -t worker@192.0.2.40 \"chmod 600 /data/field-link/nl/nl.uapi /data/field-link/nl/nl.params && sudo bash /data/field-link/nl/setup_nl.sh\"")
    return 0


def self_test():
    k_priv = base64.b64encode(bytes(range(32))).decode()
    k_pub = base64.b64encode(bytes(range(32, 64))).decode()
    k_psk = base64.b64encode(bytes(range(64, 96))).decode()
    conf = """[Interface]
PrivateKey = %s
Address = 192.0.2.40, fd58:baa6:dead::7
MTU = 1376
DNS = 1.1.1.1, 1.0.0.1
Jc = 4
Jmin = 10
Jmax = 50
S1 = 25
S2 = 45
S3 = 52
S4 = 8
H1 = 1568345186-1583944133
H2 = 1769609609-1929266766
H3 = 2003142158-2077283067
H4 = 2107410412-2111719834
I1 = <r 2><b 0x8580>
I2 =
I3 =

[Peer]
PublicKey = %s
PresharedKey = %s
AllowedIPs = 0.0.0.0/0, ::/0
Endpoint = 203.0.113.9:34567
PersistentKeepalive = 25
""" % (k_priv, k_pub, k_psk)
    ok = 0

    def check(cond, msg):
        nonlocal ok
        if not cond:
            print("self-test FAILED:", msg)
            raise SystemExit(1)
        ok += 1

    uapi, params, s = convert(conf)
    lines = uapi.split("\n")
    check(lines[0] == "set=1" and lines[1] == "private_key=" + bytes(range(32)).hex(), "private key to hex")
    check(len(lines[1]) == len("private_key=") + 64, "hex length 64")
    check("i2=" not in uapi and "i3=" not in uapi, "empty I-fields are dropped")
    check("i1=<r 2><b 0x8580>" in uapi, "signature value with spaces kept")
    check("jc=4" in lines and "s4=8" in lines and "h1=1568345186-1583944133" in lines, "awg numbers carried")
    check(lines.index("public_key=" + bytes(range(32, 64)).hex()) > lines.index("i1=<r 2><b 0x8580>"), "peer after interface")
    check("preshared_key=" + bytes(range(64, 96)).hex() in lines, "psk carried")
    check("endpoint=203.0.113.9:34567" in lines and "persistent_keepalive_interval=25" in lines, "endpoint, keepalive")
    check(lines.count("allowed_ip=0.0.0.0/0") == 1 and lines.count("allowed_ip=::/0") == 1, "two allowed_ip lines")
    check(uapi.endswith("\n\n"), "block ends with an empty line")
    check(params == "ADDR=192.0.2.40\nENDPOINT_HOST=203.0.113.9\nENDPOINT_PORT=34567\nDNS=1.1.1.1\nKEEPALIVE=25\n", "params")
    check(k_priv not in repr(s) and bytes(range(32)).hex() not in repr(s), "summary has no secret")
    check(len(s["private_key_fingerprint"]) == 8, "fingerprint length")
    try:
        convert(conf.replace("192.0.2.40", PC_ADDRESS))
        check(False, "the PC's own address must be refused")
    except SystemExit as e:
        check("REFUSED" in str(e), "refusal text")
    for bad, what in ((conf.replace(k_priv, "AAAA"), "bad private key"), (conf.replace("Endpoint = 203.0.113.9:34567", "Endpoint = nohost"), "bad endpoint"),
                      (conf.replace("PublicKey = " + k_pub, "X = 1"), "missing public key")):
        try:
            convert(bad)
            check(False, what + " must fail")
        except SystemExit as e:
            check("config error" in str(e), what)
    tmp = tempfile.mkdtemp()
    p = os.path.join(tmp, "c.conf")
    io.open(p, "w", encoding="utf-8").write(conf)
    out = os.path.join(tmp, "o")
    old = sys.stdout
    sys.stdout = buf = io.StringIO()
    try:
        main([p, "--out", out])
    finally:
        sys.stdout = old
    printed = buf.getvalue()
    check(k_priv not in printed and bytes(range(32)).hex() not in printed, "main prints no secret")
    check(io.open(os.path.join(out, "nl.uapi"), encoding="utf-8").read() == uapi, "file equals converted text")
    check("setup_nl.sh" in printed, "next-step line printed")
    print("amnezia_conf_to_nl self-test: OK (%d checks)" % ok)
    return 0


if __name__ == "__main__":
    sys.exit(main())
