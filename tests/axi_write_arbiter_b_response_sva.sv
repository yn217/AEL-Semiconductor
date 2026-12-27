// Isolated REM-037 / REQ-AWA-005 response payload check. Observe only ports.
module axi_write_arbiter_b_response_sva #(parameter int ID_W = 4) (
  input logic clk, rst_n, m_bvalid,
  input logic [1:0] s_bvalid,
  input logic [ID_W-1:0] s_bid, m_bid,
  input logic [1:0] s_bresp, m_bresp
);
  a_b_payload: assert property (@(posedge clk) disable iff (!rst_n)
    s_bvalid != 2'b00 |-> m_bvalid && s_bid == m_bid && s_bresp == m_bresp);
endmodule

bind axi_write_arbiter axi_write_arbiter_b_response_sva #(.ID_W(ID_W)) u_b_response_sva (.*);
