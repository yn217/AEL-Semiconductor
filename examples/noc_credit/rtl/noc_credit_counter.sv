// Credit counter for one output VC (REQ-NOC-001/002).
// post = pre - sent + returned. A send at credit 0, or a return at credit C
// without a send, is an environment violation: it is flagged on violation and
// the counter does not move past 0 or C. Recovery is left open by the spec.
`timescale 1ns/100ps
module noc_credit_counter #(
  parameter int C = 4,
  localparam int CR_W = $clog2(C + 1)
) (
  input  logic            clk,
  input  logic            rst_n,
  input  logic            sent,
  input  logic            returned,
  output logic [CR_W-1:0] credit,
  output logic            violation
);
  wire underflow = sent && !returned && credit == '0;
  wire overflow = returned && !sent && credit == CR_W'(C);
  assign violation = rst_n && (underflow || overflow);
  always_ff @(posedge clk) begin
    if (!rst_n) credit <= CR_W'(C);
    else if (!underflow && !overflow) begin
      if (sent && !returned) credit <= credit - 1'b1;
      else if (returned && !sent) credit <= credit + 1'b1;
    end
  end
endmodule
