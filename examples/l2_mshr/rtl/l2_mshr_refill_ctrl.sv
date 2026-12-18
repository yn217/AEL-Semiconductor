// L2 MSHR memory command and refill control (REQ-MSHR-004/005).
// One command per allocated entry, round robin among entries still to send,
// selection and payload held while the memory side stalls. Refills are
// accepted only for a WAIT_REFILL entry whose command was accepted; any other
// refill is an environment violation, flagged on refill_violation and ignored.
`timescale 1ns/100ps
module l2_mshr_refill_ctrl #(
  parameter int N = 4,
  localparam int E_W = $clog2(N)
) (
  input  logic            clk,
  input  logic            rst_n,
  input  logic [N-1:0][1:0] st,
  input  logic [N-1:0]    is_sent,
  output logic            mem_valid,
  input  logic            mem_ready,
  output logic [E_W-1:0]  mem_entry,
  output logic            sent,
  input  logic            refill_valid,
  output logic            refill_ready,
  input  logic [E_W-1:0]  refill_entry,
  output logic            refill,
  output logic            refill_violation
);
  logic cur_valid;
  logic [E_W-1:0] cur, rr;
  assign mem_valid = rst_n && cur_valid;
  assign mem_entry = cur;
  assign sent = mem_valid && mem_ready;

  logic [N-1:0] cand;
  logic pick_any;
  logic [E_W-1:0] pick;
  always_comb begin
    for (int e = 0; e < N; e++)
      cand[e] = st[e] == 2'd1 && !is_sent[e] && !(sent && cur == E_W'(e));
    pick_any = 1'b0;
    pick = '0;
    for (int k = N - 1; k >= 0; k--) begin
      logic [E_W-1:0] e;
      e = rr + E_W'(k);
      if (cand[e]) begin
        pick_any = 1'b1;
        pick = e;
      end
    end
  end

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      cur_valid <= 1'b0;
      cur <= '0;
      rr <= '0;
    end else begin
      if (sent) rr <= cur + E_W'(1);
      if (!cur_valid || sent) begin
        cur_valid <= pick_any;
        cur <= pick;
      end
    end
  end

  assign refill_ready = rst_n;
  wire refill_hs = refill_valid && refill_ready;
  wire refill_ok = st[refill_entry] == 2'd1 && is_sent[refill_entry];
  assign refill = refill_hs && refill_ok;
  assign refill_violation = refill_hs && !refill_ok;
endmodule
