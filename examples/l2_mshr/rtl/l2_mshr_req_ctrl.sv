// L2 MSHR request control: line lookup and the accept/stall decision
// (REQ-MSHR-001/002/003/006). Uses only pre-edge table state.
`timescale 1ns/100ps
module l2_mshr_req_ctrl #(
  parameter int N = 4,
  parameter int WAITERS = 2,
  parameter int LINE_W = 26,
  localparam int E_W = $clog2(N),
  localparam int C_W = $clog2(WAITERS + 1)
) (
  input  logic                   rst_n,
  input  logic                   req_valid,
  input  logic [LINE_W-1:0]      req_line,
  input  logic [N-1:0][1:0]      st,      // 0 FREE, 1 WAIT_REFILL, 2 RESPOND
  input  logic [N-1:0][LINE_W-1:0] line,
  input  logic [N-1:0][C_W-1:0]  nwait,
  output logic                   req_ready,
  output logic                   alloc,   // new entry at entry
  output logic                   merge,   // add waiter to entry
  output logic [E_W-1:0]         entry
);
  logic hit, free_any;
  logic [E_W-1:0] hit_entry, free_entry;
  always_comb begin
    hit = 1'b0;
    hit_entry = '0;
    free_any = 1'b0;
    free_entry = '0;
    for (int e = N - 1; e >= 0; e--) begin
      // REQ-MSHR-001: the full line address decides a match, not the bank.
      if (st[e] != 2'd0 && line[e] == req_line) begin
        hit = 1'b1;
        hit_entry = E_W'(e);
      end
      // REQ-MSHR-002: lowest numbered FREE entry (evaluation choice).
      if (st[e] == 2'd0) begin
        free_any = 1'b1;
        free_entry = E_W'(e);
      end
    end
  end
  // Condition table (section 4): merge only into WAIT_REFILL with a free waiter
  // slot; any other hit stalls, even when a FREE entry exists.
  wire can_merge = hit && st[hit_entry] == 2'd1 && nwait[hit_entry] < C_W'(WAITERS);
  wire can_alloc = !hit && free_any;
  assign req_ready = rst_n && (can_merge || can_alloc);
  assign merge = req_valid && req_ready && can_merge;
  assign alloc = req_valid && req_ready && can_alloc;
  assign entry = hit ? hit_entry : free_entry;
endmodule
