// Packet owner (REQ-NOC-004/005): set when a head is accepted, kept through
// owner flit gaps, credit exhaustion and output stalls, cleared only when the
// owner's tail is accepted.
`timescale 1ns/100ps
module noc_packet_owner (
  input  logic       clk,
  input  logic       rst_n,
  input  logic       accept,
  input  logic [1:0] accept_type,  // 0 head, 1 body, 2 tail, 3 single
  input  logic [1:0] accept_src,
  output logic       owner_valid,
  output logic [1:0] owner_src,
  output logic       packet_done
);
  assign packet_done = accept && (accept_type == 2'd2 || accept_type == 2'd3);
  always_ff @(posedge clk) begin
    if (!rst_n) begin
      owner_valid <= 1'b0;
      owner_src <= '0;
    end else if (accept) begin
      if (accept_type == 2'd0) begin
        owner_valid <= 1'b1;
        owner_src <= accept_src;
      end else if (accept_type == 2'd2) begin
        owner_valid <= 1'b0;
      end
    end
  end
endmodule
