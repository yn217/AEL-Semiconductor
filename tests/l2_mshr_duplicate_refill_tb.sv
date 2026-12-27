`timescale 1ns/100ps
module l2_mshr_duplicate_refill_tb;
  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;
  logic req_valid = 0, req_ready, mem_valid, mem_ready = 1, mem_bank;
  logic [3:0] req_id = 3, resp_id;
  logic [31:0] req_addr = 32'h1000;
  logic [1:0] mem_entry, refill_entry = 0;
  logic [25:0] mem_line;
  logic refill_valid = 0, refill_ready, refill_violation;
  logic [511:0] refill_data = '0, resp_data;
  logic resp_valid, resp_ready = 0;
  l2_mshr dut (.*);
  logic [1:0] entry;
  localparam logic [511:0] ORIGINAL = 512'h1234;

  initial begin
    repeat (3) @(negedge clk);
    rst_n = 1;
    req_valid = 1;
    #1;
    if (!req_ready) $fatal(1, "request not accepted");
    @(negedge clk);
    req_valid = 0;
    while (!mem_valid) @(negedge clk);
    entry = mem_entry;
    @(negedge clk);
    refill_entry = entry;
    refill_data = ORIGINAL;
    refill_valid = 1;
    #1;
    if (!refill_ready || refill_violation) $fatal(1, "legal refill rejected");
    @(negedge clk);
    // Repeat the same entry while its original response is stalled.
    refill_data = '1;
    #1;
    if (!refill_ready || !refill_violation) $fatal(1, "duplicate not diagnosed");
    @(negedge clk);
    refill_valid = 0;
    #1;
    if (!resp_valid || resp_id != 3 || resp_data != ORIGINAL)
      $fatal(1, "duplicate changed pending response");
    repeat (2) begin
      @(negedge clk);
      #1;
      if (!resp_valid || resp_id != 3 || resp_data != ORIGINAL)
        $fatal(1, "stalled response changed");
    end
    @(negedge clk);
    resp_ready = 1;
    @(negedge clk);
    #1;
    if (resp_valid) $fatal(1, "extra response after duplicate");
    $display("PASS duplicate refill diagnosed; original response preserved");
    $finish;
  end
  initial begin
    #1000;
    $fatal(1, "timeout");
  end
endmodule
