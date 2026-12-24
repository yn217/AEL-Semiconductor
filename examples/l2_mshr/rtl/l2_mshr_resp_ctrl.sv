// L2 MSHR response control (REQ-MSHR-005): one RESPOND entry at a time, its
// waiters in FIFO order, selection and payload held while the requester
// stalls, entry freed on the edge its last waiter is accepted.
`timescale 1ns/100ps
module l2_mshr_resp_ctrl #(
  parameter int N = 4,
  parameter int WAITERS = 2,
  localparam int E_W = $clog2(N),
  localparam int C_W = $clog2(WAITERS + 1),
  localparam int W_W = $clog2(WAITERS)
) (
  input  logic              clk,
  input  logic              rst_n,
  input  logic [N-1:0][1:0] st,
  input  logic [N-1:0][C_W-1:0] nwait,
  output logic              resp_valid,
  input  logic              resp_ready,
  output logic [E_W-1:0]    resp_entry,
  output logic [W_W-1:0]    resp_waiter,
  output logic              free,
  output logic [E_W-1:0]    free_entry
);
  logic cur_valid;
  logic [E_W-1:0] cur;
  logic [W_W-1:0] idx;
  assign resp_valid = rst_n && cur_valid;
  assign resp_entry = cur;
  assign resp_waiter = idx;
  wire resp_hs = resp_valid && resp_ready;
  wire last = C_W'(idx) + C_W'(1) == nwait[cur];
  assign free = resp_hs && last;
  assign free_entry = cur;

  logic pick_any;
  logic [E_W-1:0] pick;
  always_comb begin
    pick_any = 1'b0;
    pick = '0;
    for (int e = N - 1; e >= 0; e--)
      if (st[e] == 2'd2 && !(free && cur == E_W'(e))) begin
        pick_any = 1'b1;
        pick = E_W'(e);
      end
  end

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      cur_valid <= 1'b0;
      cur <= '0;
      idx <= '0;
    end else if (!cur_valid || free) begin
      cur_valid <= pick_any;
      cur <= pick;
      idx <= '0;
    end else if (resp_hs) begin
      idx <= idx + W_W'(1);
    end
  end
endmodule
