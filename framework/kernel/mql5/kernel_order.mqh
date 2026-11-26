#ifndef FRAMEWORK_KERNEL_ORDER_MQH
#define FRAMEWORK_KERNEL_ORDER_MQH
//+------------------------------------------------------------------+
//| Тип текущего выбранного объекта |
//+------------------------------------------------------------------+
enum ENUM_KERNEL_ORDER_TYPE
{
   KERNEL_ORDER_NONE, // ничего не выбрано
   KERNEL_ORDER_POSITION, // выбрана позиция
   KERNEL_ORDER_ORDER, // выбран отложенный ордер
   KERNEL_ORDER_HISTORY // выбран исторический ордер
};
ulong _kernel_order_current_ticket = 0;
ENUM_KERNEL_ORDER_TYPE _kernel_order_current_type = KERNEL_ORDER_NONE;
//+------------------------------------------------------------------+
//| Класс для работы с ордерами/позициями в MQL5 |
//+------------------------------------------------------------------+
class kernel_order
{
public:
   //--- Возвращает общее количество позиций и отложенных ордеров
   static int count()
   {
      return PositionsTotal() + OrdersTotal();
   }
   //--- Возвращает общее количество ордеров в истории
   static int count_history()
   {
      HistorySelect(0, TimeCurrent());
      return HistoryOrdersTotal();
   }
   //--- Выбрать позицию или отложенный ордер по индексу (объединённый список)
   static bool select_by_index(int index)
   {
      int positions = PositionsTotal();
      if(index < positions)
      {
         ulong ticket = PositionGetTicket(index);
         if(ticket > 0 && PositionSelectByTicket(ticket))
         {
            _kernel_order_current_ticket = ticket;
            _kernel_order_current_type = KERNEL_ORDER_POSITION;
            return true;
         }
         return false;
      }
      else
      {
         int orders_index = index - positions;
         if(orders_index < OrdersTotal())
         {
            ulong ticket = OrderGetTicket(orders_index);
            if(ticket > 0)
            {
               _kernel_order_current_ticket = ticket;
               _kernel_order_current_type = KERNEL_ORDER_ORDER;
               return true;
            }
         }
         return false;
      }
   }
   //--- Выбрать позицию или отложенный ордер по тикету
   static bool select_by_ticket(int ticket)
   {
      ulong tkt = (ulong)ticket;
      // Проверим позицию
      if(PositionSelectByTicket(tkt))
      {
         _kernel_order_current_ticket = tkt;
         _kernel_order_current_type = KERNEL_ORDER_POSITION;
         return true;
      }
      // Проверим отложенные ордера перебором
      for(int i = 0; i < OrdersTotal(); i++)
      {
         ulong ord_ticket = OrderGetTicket(i);
         if(ord_ticket == tkt)
         {
            _kernel_order_current_ticket = tkt;
            _kernel_order_current_type = KERNEL_ORDER_ORDER;
            return true;
         }
      }
      return false;
   }
   //--- Выбрать ордер из истории по индексу
   static bool select_by_index_history(int index)
   {
      HistorySelect(0, TimeCurrent());
      ulong ticket = HistoryOrderGetTicket(index);
      if(ticket > 0)
      {
         _kernel_order_current_ticket = ticket;
         _kernel_order_current_type = KERNEL_ORDER_HISTORY;
         return true;
      }
      return false;
   }
   //--- Выбрать ордер из истории по тикету
   static bool select_by_ticket_history(int ticket)
   {
      HistorySelect(0, TimeCurrent());
      if(HistoryOrderSelect(ticket))
      {
         _kernel_order_current_ticket = (ulong)ticket;
         _kernel_order_current_type = KERNEL_ORDER_HISTORY;
         return true;
      }
      return false;
   }
   //--- Отправить рыночный ордер
   static int send(int magic_number,
                   enum_order_operation_type order_type,
                   double price,
                   double lot,
                   int slippage,
                   string comment,
                   color col)
   {
      MqlTradeRequest request = {};
      MqlTradeResult result = {};
      request.action = TRADE_ACTION_DEAL;
      request.magic = magic_number;
      request.symbol = CURRENT_SYMBOL;
      request.volume = lot;
      request.price = price;
      request.deviation = slippage;
      request.type = convert_order_operation_type(order_type);
      request.type_filling = ORDER_FILLING_FOK;
      request.type_time = ORDER_TIME_GTC;
      request.comment = comment;
      if(OrderSend(request, result))
      {
         if(result.retcode == TRADE_RETCODE_DONE)
            return (int)result.order;
         else
            Print("OrderSend failed, retcode=", result.retcode);
      }
      return -1;
   }
   //--- Отправить отложенный ордер
   static int send_stop(int magic_number,
                        enum_order_operation_type order_stop_type,
                        double price,
                        double lot,
                        string comment,
                        color col)
   {
      MqlTradeRequest request = {};
      MqlTradeResult result = {};
      request.action = TRADE_ACTION_PENDING;
      request.magic = magic_number;
      request.symbol = CURRENT_SYMBOL;
      request.volume = lot;
      request.price = price;
      request.type = convert_order_operation_type(order_stop_type);
      request.type_time = ORDER_TIME_GTC;
      request.comment = comment;
      if(OrderSend(request, result))
      {
         if(result.retcode == TRADE_RETCODE_DONE)
            return (int)result.order;
         else
            Print("OrderSend pending failed, retcode=", result.retcode);
      }
      return -1;
   }
   //--- Установить цену открытия для отложенного ордера
   static bool set_price(int ticket, double price, color order_color)
   {
      if(!select_by_ticket(ticket) || _kernel_order_current_type != KERNEL_ORDER_ORDER)
         return false;
      MqlTradeRequest request = {};
      MqlTradeResult result = {};
      request.action = TRADE_ACTION_MODIFY;
      request.order = ticket;
      request.price = price;
      request.sl = stop_loss();
      request.tp = take_profit();
      request.type_time = ORDER_TIME_GTC;
      return OrderSend(request, result) && result.retcode == TRADE_RETCODE_DONE;
   }
   //--- Удалить отложенный ордер
   static bool delete_stop(int ticket, color order_color)
   {
      MqlTradeRequest request = {};
      MqlTradeResult result = {};
      request.action = TRADE_ACTION_REMOVE;
      request.order = ticket;
      return OrderSend(request, result) && result.retcode == TRADE_RETCODE_DONE;
   }
   //--- Закрыть позицию
   static bool close(int ticket,
                     double lot,
                     double price_close,
                     double slippage,
                     color order_color)
   {
      if(!select_by_ticket(ticket) || _kernel_order_current_type != KERNEL_ORDER_POSITION)
         return false;
      MqlTradeRequest request = {};
      MqlTradeResult result = {};
      request.action = TRADE_ACTION_DEAL;
      request.position = ticket;
      request.symbol = symbol();
      request.volume = lot;
      request.price = price_close;
      request.deviation = (uint)slippage;
      ENUM_POSITION_TYPE pos_type = (ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE);
      request.type = (pos_type == POSITION_TYPE_BUY) ? ORDER_TYPE_SELL : ORDER_TYPE_BUY;
      request.type_filling = ORDER_FILLING_FOK;
      request.type_time = ORDER_TIME_GTC;
      return OrderSend(request, result) && result.retcode == TRADE_RETCODE_DONE;
   }
   //--- Установить Take Profit для позиции или отложенного ордера
   static bool set_tp(int magic_number, int ticket, double tp)
   {
      if(!select_by_ticket(ticket))
         return false;
      MqlTradeRequest request = {};
      MqlTradeResult result = {};
      request.symbol = symbol();
      request.tp = tp;
      request.magic = magic_number;
      if(_kernel_order_current_type == KERNEL_ORDER_POSITION)
      {
         request.action = TRADE_ACTION_SLTP;
         request.position = ticket;
         request.sl = stop_loss();
      }
      else if(_kernel_order_current_type == KERNEL_ORDER_ORDER)
      {
         request.action = TRADE_ACTION_MODIFY;
         request.order = ticket;
         request.sl = stop_loss();
         request.price = open_price();
      }
      else
         return false;
      return OrderSend(request, result) && result.retcode == TRADE_RETCODE_DONE;
   }
   //--- Установить Stop Loss и Take Profit для позиции или ордера
   static bool set_sl_tp(int ticket, double sl, double tp)
   {
      if(!select_by_ticket(ticket))
         return false;
      MqlTradeRequest request = {};
      MqlTradeResult result = {};
      request.symbol = symbol();
      request.sl = sl;
      request.tp = tp;
      if(_kernel_order_current_type == KERNEL_ORDER_POSITION)
      {
         request.action = TRADE_ACTION_SLTP;
         request.position = ticket;
      }
      else if(_kernel_order_current_type == KERNEL_ORDER_ORDER)
      {
         request.action = TRADE_ACTION_MODIFY;
         request.order = ticket;
         request.price = open_price();
      }
      else
         return false;
      return OrderSend(request, result) && result.retcode == TRADE_RETCODE_DONE;
   }
   //--- Установить цену, SL и TP для отложенного ордера
   static bool set_sl_tp_price(int ticket, double sl, double tp, double price)
   {
      if(!select_by_ticket(ticket) || _kernel_order_current_type != KERNEL_ORDER_ORDER)
         return false;
      MqlTradeRequest request = {};
      MqlTradeResult result = {};
      request.action = TRADE_ACTION_MODIFY;
      request.order = ticket;
      request.price = price;
      request.sl = sl;
      request.tp = tp;
      request.type_time = ORDER_TIME_GTC;
      return OrderSend(request, result) && result.retcode == TRADE_RETCODE_DONE;
   }
   //--- Свойства выбранного объекта (позиция, отложка или история)
   static string symbol()
   {
      switch(_kernel_order_current_type)
      {
         case KERNEL_ORDER_POSITION: return PositionGetString(POSITION_SYMBOL);
         case KERNEL_ORDER_ORDER: return OrderGetString(ORDER_SYMBOL);
         case KERNEL_ORDER_HISTORY: return HistoryOrderGetString(_kernel_order_current_ticket, ORDER_SYMBOL);
         default: return "";
      }
   }
   static long magic_number()
   {
      switch(_kernel_order_current_type)
      {
         case KERNEL_ORDER_POSITION: return PositionGetInteger(POSITION_MAGIC);
         case KERNEL_ORDER_ORDER: return OrderGetInteger(ORDER_MAGIC);
         case KERNEL_ORDER_HISTORY: return HistoryOrderGetInteger(_kernel_order_current_ticket, ORDER_MAGIC);
         default: return 0;
      }
   }
   static enum_order_operation_type type()
   {
      switch(_kernel_order_current_type)
      {
         case KERNEL_ORDER_POSITION:
            {
               ENUM_POSITION_TYPE pt = (ENUM_POSITION_TYPE)PositionGetInteger(POSITION_TYPE);
               return (pt == POSITION_TYPE_BUY) ? order_operation_buy : order_operation_sell;
            }
         case KERNEL_ORDER_ORDER:
            {
               ENUM_ORDER_TYPE ot = (ENUM_ORDER_TYPE)OrderGetInteger(ORDER_TYPE);
               return convert_to_order_operation_type(ot);
            }
         case KERNEL_ORDER_HISTORY:
            {
               ENUM_ORDER_TYPE ot = (ENUM_ORDER_TYPE)HistoryOrderGetInteger(_kernel_order_current_ticket, ORDER_TYPE);
               return convert_to_order_operation_type(ot);
            }
         default: return order_operation_none;
      }
   }
   static ulong ticket()
   {
      return _kernel_order_current_ticket;
   }
   static double lots()
   {
      switch(_kernel_order_current_type)
      {
         case KERNEL_ORDER_POSITION: return PositionGetDouble(POSITION_VOLUME);
         case KERNEL_ORDER_ORDER: return OrderGetDouble(ORDER_VOLUME_CURRENT);
         case KERNEL_ORDER_HISTORY: return HistoryOrderGetDouble(_kernel_order_current_ticket, ORDER_VOLUME_INITIAL);
         default: return 0.0;
      }
   }
   static double open_price()
   {
      switch(_kernel_order_current_type)
      {
         case KERNEL_ORDER_POSITION: return PositionGetDouble(POSITION_PRICE_OPEN);
         case KERNEL_ORDER_ORDER: return OrderGetDouble(ORDER_PRICE_OPEN);
         case KERNEL_ORDER_HISTORY: return HistoryOrderGetDouble(_kernel_order_current_ticket, ORDER_PRICE_OPEN);
         default: return 0.0;
      }
   }
   static double take_profit()
   {
      switch(_kernel_order_current_type)
      {
         case KERNEL_ORDER_POSITION: return PositionGetDouble(POSITION_TP);
         case KERNEL_ORDER_ORDER: return OrderGetDouble(ORDER_TP);
         case KERNEL_ORDER_HISTORY: return HistoryOrderGetDouble(_kernel_order_current_ticket, ORDER_TP);
         default: return 0.0;
      }
   }
   static double stop_loss()
   {
      switch(_kernel_order_current_type)
      {
         case KERNEL_ORDER_POSITION: return PositionGetDouble(POSITION_SL);
         case KERNEL_ORDER_ORDER: return OrderGetDouble(ORDER_SL);
         case KERNEL_ORDER_HISTORY: return HistoryOrderGetDouble(_kernel_order_current_ticket, ORDER_SL);
         default: return 0.0;
      }
   }
   static double commission()
   {
      switch(_kernel_order_current_type)
      {
         case KERNEL_ORDER_POSITION:
            {
               long pos_id = PositionGetInteger(POSITION_IDENTIFIER);
               if(!HistorySelectByPosition(pos_id)) return 0.0;
               double comm = 0.0;
               int deals_total = HistoryDealsTotal();
               for(int i = 0; i < deals_total; i++)
               {
                  ulong deal_ticket = HistoryDealGetTicket(i);
                  if(deal_ticket > 0)
                  {
                     comm += HistoryDealGetDouble(deal_ticket, DEAL_COMMISSION);
                  }
               }
               return comm;
            }
         case KERNEL_ORDER_ORDER: return 0.0;
         case KERNEL_ORDER_HISTORY:
            {
               long pos_id = HistoryOrderGetInteger(_kernel_order_current_ticket, ORDER_POSITION_ID);
               if(pos_id == 0 || !HistorySelectByPosition(pos_id)) return 0.0;
               double comm = 0.0;
               int deals_total = HistoryDealsTotal();
               for(int i = 0; i < deals_total; i++)
               {
                  ulong deal_ticket = HistoryDealGetTicket(i);
                  if(deal_ticket > 0)
                  {
                     comm += HistoryDealGetDouble(deal_ticket, DEAL_COMMISSION);
                  }
               }
               return comm;
            }
         default: return 0.0;
      }
   }
   static double swap()
   {
      switch(_kernel_order_current_type)
      {
         case KERNEL_ORDER_POSITION:
            {
               long pos_id = PositionGetInteger(POSITION_IDENTIFIER);
               if(!HistorySelectByPosition(pos_id)) return 0.0;
               double sw = 0.0;
               int deals_total = HistoryDealsTotal();
               for(int i = 0; i < deals_total; i++)
               {
                  ulong deal_ticket = HistoryDealGetTicket(i);
                  if(deal_ticket > 0)
                  {
                     sw += HistoryDealGetDouble(deal_ticket, DEAL_SWAP);
                  }
               }
               return sw;
            }
         case KERNEL_ORDER_ORDER: return 0.0;
         case KERNEL_ORDER_HISTORY:
            {
               long pos_id = HistoryOrderGetInteger(_kernel_order_current_ticket, ORDER_POSITION_ID);
               if(pos_id == 0 || !HistorySelectByPosition(pos_id)) return 0.0;
               double sw = 0.0;
               int deals_total = HistoryDealsTotal();
               for(int i = 0; i < deals_total; i++)
               {
                  ulong deal_ticket = HistoryDealGetTicket(i);
                  if(deal_ticket > 0)
                  {
                     sw += HistoryDealGetDouble(deal_ticket, DEAL_SWAP);
                  }
               }
               return sw;
            }
         default: return 0.0;
      }
   }
   static datetime open_time()
   {
      switch(_kernel_order_current_type)
      {
         case KERNEL_ORDER_POSITION: return (datetime)PositionGetInteger(POSITION_TIME);
         case KERNEL_ORDER_ORDER: return (datetime)OrderGetInteger(ORDER_TIME_SETUP);
         case KERNEL_ORDER_HISTORY: return (datetime)HistoryOrderGetInteger(_kernel_order_current_ticket, ORDER_TIME_SETUP);
         default: return 0;
      }
   }
   static datetime close_time()
   {
      switch(_kernel_order_current_type)
      {
         case KERNEL_ORDER_POSITION:
         case KERNEL_ORDER_ORDER:
            return 0;
         case KERNEL_ORDER_HISTORY:
            return (datetime)HistoryOrderGetInteger(_kernel_order_current_ticket, ORDER_TIME_DONE);
         default:
            return 0;
      }
   }
   static int position_id()
   {
      if(_kernel_order_current_type == KERNEL_ORDER_HISTORY)
         return (int)HistoryOrderGetInteger(_kernel_order_current_ticket, ORDER_POSITION_ID);
      return 0;
   }
private:
   static ENUM_ORDER_TYPE convert_order_operation_type(enum_order_operation_type type)
   {
      switch(type)
      {
         case order_operation_buy: return ORDER_TYPE_BUY;
         case order_operation_sell: return ORDER_TYPE_SELL;
         case order_operation_buy_stop: return ORDER_TYPE_BUY_STOP;
         case order_operation_buy_limit: return ORDER_TYPE_BUY_LIMIT;
         case order_operation_sell_stop: return ORDER_TYPE_SELL_STOP;
         case order_operatione_sell_limit: return ORDER_TYPE_SELL_LIMIT;
         default: return (ENUM_ORDER_TYPE)-1;
      }
   }
   static enum_order_operation_type convert_to_order_operation_type(ENUM_ORDER_TYPE type)
   {
      switch(type)
      {
         case ORDER_TYPE_BUY: return order_operation_buy;
         case ORDER_TYPE_SELL: return order_operation_sell;
         case ORDER_TYPE_BUY_STOP: return order_operation_buy_stop;
         case ORDER_TYPE_BUY_LIMIT: return order_operation_buy_limit;
         case ORDER_TYPE_SELL_STOP: return order_operation_sell_stop;
         case ORDER_TYPE_SELL_LIMIT: return order_operatione_sell_limit;
         default: return order_operation_none;
      }
   }
};
#endif