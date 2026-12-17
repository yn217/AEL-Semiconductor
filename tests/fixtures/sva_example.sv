module sva_example(input logic clk, rst_n, req, ack);
  property p_ack;
    @(posedge clk) disable iff (!rst_n) req |=> ack;
  endproperty
  a_ack: assert property (p_ack);
  c_req: cover property (@(posedge clk) disable iff (!rst_n) req ##1 ack);
  a_same: assert property (@(posedge clk) req |-> ack);
endmodule
