#ifndef FRAMEWORK_KERNEL_ACCOUNT_MQH
#define FRAMEWORK_KERNEL_ACCOUNT_MQH

class kernel_account {
public:
   static string company() {
      return AccountInfoString(ACCOUNT_COMPANY);
   }

   static string server() {
      return AccountInfoString(ACCOUNT_SERVER);
   }

   static int stopout_level() {
      return (int)AccountInfoDouble(ACCOUNT_MARGIN_SO_SO);
   }

   static int stopout_mode() {
      return (int)AccountInfoInteger(ACCOUNT_MARGIN_SO_MODE);
   }

   static double balance() {
      return AccountInfoDouble(ACCOUNT_BALANCE);
   }

   static double equity() {
      return AccountInfoDouble(ACCOUNT_EQUITY);
   }

   static long number() {
      return AccountInfoInteger(ACCOUNT_LOGIN);
   }

   static string currency() {
      return AccountInfoString(ACCOUNT_CURRENCY);
   }

   static bool is_testing() {
      return MQLInfoInteger(MQL_TESTER) != 0;
   }

   static bool is_optimization() {
      return MQLInfoInteger(MQL_OPTIMIZATION) != 0;
   }

   static bool is_trade_allowed() {
      return MQLInfoInteger(MQL_TRADE_ALLOWED) != 0;
   }

   static int digits() {
      return _Digits;
   }

   static double free_margin() {
      return AccountInfoDouble(ACCOUNT_MARGIN_FREE);
   }

   static double free_margin_check(string symbol,
                                   enum_order_operation_type order_type,
                                   double lot)
   {
      ENUM_ORDER_TYPE mt5_type;
      switch(order_type)
      {
         case order_operation_buy: mt5_type = ORDER_TYPE_BUY; break;
         case order_operation_sell: mt5_type = ORDER_TYPE_SELL; break;
         case order_operation_buy_stop: mt5_type = ORDER_TYPE_BUY_STOP; break;
         case order_operation_buy_limit: mt5_type = ORDER_TYPE_BUY_LIMIT; break;
         case order_operation_sell_stop: mt5_type = ORDER_TYPE_SELL_STOP; break;
         case order_operatione_sell_limit: mt5_type = ORDER_TYPE_SELL_LIMIT; break;
         default: return -1;
      }
      double price = (mt5_type == ORDER_TYPE_BUY || mt5_type == ORDER_TYPE_BUY_LIMIT || mt5_type == ORDER_TYPE_BUY_STOP) ?
                     SymbolInfoDouble(symbol, SYMBOL_ASK) :
                     SymbolInfoDouble(symbol, SYMBOL_BID);
      double margin;
      if(OrderCalcMargin(mt5_type, symbol, lot, price, margin))
      {
         double free = AccountInfoDouble(ACCOUNT_MARGIN_FREE);
         return free - margin;
      }
      return -1;
   }

   static int leverage() {
      return (int)AccountInfoInteger(ACCOUNT_LEVERAGE);
   }
};

#endif