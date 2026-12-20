// Port-level SVA for the L2 MSHR evaluation fixture (L35, REM-049).
// Bound to l2_mshr; uses ports only, never entry state or controller registers.
// A failure prints "SVA_FAIL <name> <time>" and the run continues, so the
// oracle can report it next to its own checkpoints.
`timescale 1ns/100ps
module l2_mshr_port_sva #(parameter int E_W = 2, LINE_W = 26, ID_W = 4, DATA_W = 512) (
  input logic clk, rst_n,
  input logic req_ready, mem_valid, mem_ready, mem_bank,
  input logic refill_valid, refill_violation, resp_valid, resp_ready,
  input logic [E_W-1:0] mem_entry,
  input logic [LINE_W-1:0] mem_line,
  input logic [ID_W-1:0] resp_id,
  input logic [DATA_W-1:0] resp_data
);
  // REQ-MSHR-004: command selection and payload held while the memory stalls.
  a_cmd_hold: assert property (@(posedge clk) disable iff (!rst_n)
      (mem_valid && !mem_ready) |=> (mem_valid && $stable(mem_entry) && $stable(mem_line)))
    else $display("SVA_FAIL a_cmd_hold %0t", $time);
  // REQ-MSHR-001: the bank is the line address's low bit.
  a_cmd_bank: assert property (@(posedge clk) mem_valid |-> mem_bank == mem_line[0])
    else $display("SVA_FAIL a_cmd_bank %0t", $time);
  // REQ-MSHR-005: response selection and payload held while the requester stalls.
  a_resp_hold: assert property (@(posedge clk) disable iff (!rst_n)
      (resp_valid && !resp_ready) |=> (resp_valid && $stable(resp_id) && $stable(resp_data)))
    else $display("SVA_FAIL a_resp_hold %0t", $time);
  // REQ-MSHR-004: the violation flag only accompanies a refill.
  a_flag_with_refill: assert property (@(posedge clk) refill_violation |-> refill_valid)
    else $display("SVA_FAIL a_flag_with_refill %0t", $time);
  // REQ-MSHR-007: nothing is offered while reset is asserted.
  a_reset_quiet: assert property (@(posedge clk) !rst_n |-> (!req_ready && !mem_valid && !resp_valid))
    else $display("SVA_FAIL a_reset_quiet %0t", $time);
endmodule

bind l2_mshr l2_mshr_port_sva #(.E_W(E_W), .LINE_W(LINE_W), .ID_W(ID_W), .DATA_W(DATA_W)) u_port_sva (.*);
