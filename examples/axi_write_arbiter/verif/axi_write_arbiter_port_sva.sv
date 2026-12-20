// Port-level SVA for the AXI write arbiter evaluation fixture (L32, REM-037).
// Bound to axi_write_arbiter; uses ports only, never state, owner or counters.
// A failure prints "SVA_FAIL <name> <cycle time>" and the run continues, so the
// oracle can report it next to its own checkpoints.
`timescale 1ns/100ps
module axi_write_arbiter_port_sva #(parameter int ID_W = 4, ADDR_W = 32, DATA_W = 32) (
  input logic clk, rst_n,
  input logic [1:0] s_awvalid, s_awready, s_wvalid, s_wready, s_bvalid, s_bready,
  input logic m_awvalid, m_awready, m_wvalid, m_wready, m_bvalid, m_bready,
  input logic [ID_W-1:0] m_awid,
  input logic [ADDR_W-1:0] m_awaddr,
  input logic [7:0] m_awlen
);
  // REQ-AWA-001/003/005: at most one initiator is given READY or BVALID.
  a_one_awready: assert property (@(posedge clk) $onehot0(s_awready))
    else $display("SVA_FAIL a_one_awready %0t", $time);
  a_one_wready: assert property (@(posedge clk) $onehot0(s_wready))
    else $display("SVA_FAIL a_one_wready %0t", $time);
  a_one_bvalid: assert property (@(posedge clk) $onehot0(s_bvalid))
    else $display("SVA_FAIL a_one_bvalid %0t", $time);
  // READY only to a requesting initiator.
  a_awready_needs_valid: assert property (@(posedge clk) (s_awready & ~s_awvalid) == 2'b00)
    else $display("SVA_FAIL a_awready_needs_valid %0t", $time);
  // REQ-AWA-002: the target AW payload is held while stalled.
  a_aw_stable: assert property (@(posedge clk) disable iff (!rst_n)
      (m_awvalid && !m_awready) |=> (m_awvalid && $stable(m_awid) && $stable(m_awaddr) && $stable(m_awlen)))
    else $display("SVA_FAIL a_aw_stable %0t", $time);
  // REQ-AWA-001: no new AW input while the target AW or W or B is still open.
  a_no_aw_while_busy: assert property (@(posedge clk) (m_awvalid || m_wvalid || m_bvalid) |-> s_awready == 2'b00)
    else $display("SVA_FAIL a_no_aw_while_busy %0t", $time);
  // REQ-AWA-007: nothing is offered while reset is asserted.
  a_reset_quiet: assert property (@(posedge clk) !rst_n |->
      (s_awready == 2'b00 && s_wready == 2'b00 && s_bvalid == 2'b00 && !m_awvalid && !m_wvalid && !m_bready))
    else $display("SVA_FAIL a_reset_quiet %0t", $time);
endmodule

bind axi_write_arbiter axi_write_arbiter_port_sva #(.ID_W(ID_W), .ADDR_W(ADDR_W), .DATA_W(DATA_W)) u_port_sva (.*);
