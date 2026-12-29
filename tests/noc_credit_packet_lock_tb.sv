// Directed REQ-NOC-003..006: a stalled tail cannot release the packet owner.
`timescale 1ns/100ps
module noc_credit_packet_lock_tb;
  localparam logic [1:0] HEAD = 0, BODY = 1, TAIL = 2, SINGLE = 3;
  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;
  logic [1:0] in_valid = 0, in_ready, in_vc = 0;
  logic [1:0][1:0] in_type = '0;
  logic [1:0][63:0] in_data = '0;
  logic out_valid, out_ready = 0, out_vc;
  logic [1:0] out_type, credit_return = 0, credit_violation;
  logic [63:0] out_data;
  noc_credit dut (.*);

  // Tasks start and finish at falling edges. Inputs are sampled at rising edges.
  task automatic push(int port_index, bit vc, logic [1:0] typ, logic [63:0] data);
    in_valid[port_index] = 1;
    in_vc[port_index] = vc;
    in_type[port_index] = typ;
    in_data[port_index] = data;
    #1;
    while (!in_ready[port_index]) begin @(negedge clk); #1; end
    @(negedge clk);
    in_valid[port_index] = 0;
  endtask

  task automatic check_output(bit vc, logic [1:0] typ, logic [63:0] data);
    #1;
    if (!out_valid || out_vc !== vc || out_type !== typ || out_data !== data ||
        (|credit_violation)) $fatal(1, "unexpected output");
  endtask

  task automatic accept_output(bit vc, logic [1:0] typ, logic [63:0] data);
    check_output(vc, typ, data);
    out_ready = 1;
    @(negedge clk);
    out_ready = 0;
  endtask

  initial begin
    repeat (3) @(negedge clk);
    rst_n = 1;
    push(0, 0, HEAD, 64'd10);
    // A competing single arrives while the first head is stalled.
    push(1, 1, SINGLE, 64'd20);
    repeat (2) begin
      check_output(0, HEAD, 64'd10);
      @(negedge clk);
    end
    accept_output(0, HEAD, 64'd10);
    // The other VC must wait for the owner even when its next flit is absent.
    #1;
    if (out_valid) $fatal(1, "competing packet interleaved during owner gap");
    @(negedge clk);
    for (int i = 0; i < 3; i++) begin
      push(0, 0, BODY, 64'(11 + i));
      accept_output(0, BODY, 64'(11 + i));
    end
    push(0, 0, TAIL, 64'd14);
    #1;
    if (out_valid) $fatal(1, "owner sent with exhausted credit");
    @(negedge clk);
    credit_return = 2'b01;
    #1;
    if (out_valid) $fatal(1, "same-edge return used before the edge");
    @(negedge clk);
    credit_return = 0;
    // Tail presentation alone must not release the owner.
    repeat (3) begin
      check_output(0, TAIL, 64'd14);
      @(negedge clk);
    end
    accept_output(0, TAIL, 64'd14);
    accept_output(1, SINGLE, 64'd20);
    #1;
    if (out_valid) $fatal(1, "duplicate output after drain");
    $display("PASS packet lock and credit boundary");
    $finish;
  end
  initial begin #3000; $fatal(1, "timeout"); end
endmodule
