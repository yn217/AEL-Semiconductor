`timescale 1ns/100ps
module l2_mshr_free_alloc_tb;
  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;
  logic req_valid = 0, req_ready, mem_valid, mem_ready = 0, mem_bank;
  logic [3:0] req_id = 0, resp_id;
  logic [31:0] req_addr = 0;
  logic [1:0] mem_entry, refill_entry = 0;
  logic [25:0] mem_line;
  logic refill_valid = 0, refill_ready, refill_violation;
  logic [511:0] refill_data = '0, resp_data;
  logic resp_valid, resp_ready = 0;
  logic [1:0] entries [4];
  l2_mshr dut (.*);

  // Called and returned on falling edges. All decisions use pre-edge ports.
  task automatic prepare(int count);
    rst_n = 0; req_valid = 0; mem_ready = 0;
    refill_valid = 0; resp_ready = 0;
    repeat (2) @(negedge clk);
    rst_n = 1;
    for (int i = 0; i < count; i++) begin
      req_valid = 1; req_id = 4'(i); req_addr = 32'h1000 + 32'(i * 64);
      #1;
      if (!req_ready) $fatal(1, "allocation rejected");
      @(negedge clk);
    end
    req_valid = 0; mem_ready = 1;
    for (int i = 0; i < count; ) begin
      #1;
      if (mem_valid) begin
        int line_index;
        line_index = int'(mem_line) - ('h1000 >> 6);
        if (line_index < 0 || line_index >= count || mem_bank != mem_line[0])
          $fatal(1, "unexpected command line or bank");
        entries[line_index] = mem_entry;
        i++;
      end
      @(negedge clk);
    end
    mem_ready = 0;
    refill_valid = 1; refill_entry = entries[0]; refill_data = 512'h1234;
    #1;
    if (!refill_ready || refill_violation) $fatal(1, "refill rejected");
    @(negedge clk);
    refill_valid = 0;
    while (!resp_valid) @(negedge clk);
    if (resp_id != 0 || resp_data != 512'h1234) $fatal(1, "wrong first response");
  endtask

  initial begin
    @(negedge clk);
    // Full before the edge: the retiring entry is unavailable for allocation.
    prepare(4);
    req_valid = 1; req_id = 8; req_addr = 32'h2000; resp_ready = 1;
    #1;
    if (!resp_valid || req_ready) $fatal(1, "full allocation used retiring entry");
    @(negedge clk);
    #1;
    if (!req_ready) $fatal(1, "freed entry unavailable next cycle");
    @(negedge clk);
    req_valid = 0;
    @(negedge clk);
    // With a pre-existing FREE entry, another line can allocate on retirement.
    prepare(2);
    req_valid = 1; req_id = 8; req_addr = 32'h2000; resp_ready = 1;
    #1;
    if (!resp_valid || !req_ready) $fatal(1, "free allocation blocked");
    @(negedge clk);
    req_valid = 0;
    @(negedge clk);
    // A hit on the responding line stalls even if other entries are free.
    prepare(2);
    req_valid = 1; req_id = 8; req_addr = 32'h1000; resp_ready = 1;
    #1;
    if (!resp_valid || req_ready) $fatal(1, "responding line accepted too early");
    @(negedge clk);
    #1;
    if (!req_ready) $fatal(1, "released line cannot allocate next cycle");
    @(negedge clk);
    req_valid = 0;
    $display("PASS pre-edge free allocation boundaries");
    $finish;
  end
  initial begin
    #2000;
    $fatal(1, "timeout");
  end
endmodule
