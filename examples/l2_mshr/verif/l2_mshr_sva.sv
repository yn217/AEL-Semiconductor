// SVA for the L2 MSHR evaluation RTL (REM-049). Written from specs/l2_mshr.md only.
// Executed with the parameterized bind in tests/test_ip_sva_rtl.py.
// Run with Verilator 5.020 and 5.052 by tests/test_l2_mshr_rtl_oracle.py (#211).
// Bind: bind l2_mshr l2_mshr_sva u_sva (.*);
`timescale 1ns/100ps
module l2_mshr_sva #(
  parameter int ID_W = 4, parameter int DATA_W = 512, parameter int E_W = 2, parameter int LINE_W = 26
) (
  input logic clk, input logic rst_n,
  input logic mem_valid, input logic mem_ready,
  input logic [E_W-1:0] mem_entry, input logic [LINE_W-1:0] mem_line,
  input logic resp_valid, input logic resp_ready,
  input logic [ID_W-1:0] resp_id, input logic [DATA_W-1:0] resp_data
);
  // Each property names its own reset handling. The simulator version 5.020 does not support a
  // "default disable iff (!rst_n)", and it would also switch off a_reset_quiet, whose antecedent is
  // the reset itself.

  // REQ-MSHR-004: selection and payload held until the command is accepted.
  a_mem_hold: assert property (@(posedge clk) disable iff (!rst_n)
    mem_valid && !mem_ready |=> mem_valid && $stable(mem_entry) && $stable(mem_line));
  // REQ-MSHR-005: response payload held while the requester stalls.
  a_resp_hold: assert property (@(posedge clk) disable iff (!rst_n)
    resp_valid && !resp_ready |=> resp_valid && $stable(resp_id) && $stable(resp_data));
  // REQ-MSHR-007: no outputs valid in the cycle after reset.
  a_reset_quiet: assert property (@(posedge clk) !rst_n |=> !mem_valid && !resp_valid);
endmodule
