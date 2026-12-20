// VC arbiter (REQ-NOC-003): with no packet owner and no pending output, pick
// one source whose head flit is a head or single and whose VC has pre-edge
// credit, round robin over the four (input, VC) sources. A presented but not
// accepted choice is held as pending until accepted.
`timescale 1ns/100ps
module noc_vc_arbiter #(
  parameter int S = 4
) (
  input  logic          clk,
  input  logic          rst_n,
  input  logic          owner_valid,
  input  logic [S-1:0]  eligible,     // head/single at the FIFO head with credit
  input  logic          out_valid,
  input  logic          out_ready,
  input  logic          packet_done,  // tail or single accepted
  input  logic [1:0]    done_src,
  output logic          arb_valid,
  output logic [1:0]    arb_src
);
  logic pend_valid;
  logic [1:0] pend_src, rr;
  logic pick_any;
  logic [1:0] pick;
  always_comb begin
    pick_any = 1'b0;
    pick = '0;
    for (int k = S - 1; k >= 0; k--) begin
      logic [1:0] s;
      s = rr + 2'(k);
      if (eligible[s]) begin
        pick_any = 1'b1;
        pick = s;
      end
    end
  end
  assign arb_valid = !owner_valid && (pend_valid || pick_any);
  assign arb_src = pend_valid ? pend_src : pick;

  always_ff @(posedge clk) begin
    if (!rst_n) begin
      pend_valid <= 1'b0;
      pend_src <= '0;
      rr <= '0;
    end else begin
      // Hold a presented choice while the output stalls.
      if (!owner_valid && out_valid && !out_ready) begin
        pend_valid <= 1'b1;
        pend_src <= arb_src;
      end else if (out_valid && out_ready) begin
        pend_valid <= 1'b0;
      end
      // REQ-NOC-005: advance on tail or single acceptance.
      if (packet_done) rr <= done_src + 2'd1;
    end
  end
endmodule
