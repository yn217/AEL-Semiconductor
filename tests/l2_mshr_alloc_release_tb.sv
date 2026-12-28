`timescale 1ns/100ps
module l2_mshr_alloc_release_tb;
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
  l2_mshr dut (.*);

  task automatic reset_dut();
    rst_n = 0; req_valid = 0; mem_ready = 0; refill_valid = 0; resp_ready = 0;
    repeat (2) @(negedge clk);
    rst_n = 1;
  endtask

  // Ready is read before the edge; the request is taken on that edge when ready.
  task automatic request(logic [3:0] id, logic [31:0] addr, logic expect_ready);
    req_valid = 1; req_id = id; req_addr = addr;
    #1;
    if (req_ready != expect_ready) $fatal(1, "request ready %b, expected %b", req_ready, expect_ready);
    @(negedge clk);
    req_valid = 0;
  endtask

  // Takes one command per expected line; each entry may be sent only once.
  task automatic drain_commands(int count, output logic [3:0] seen);
    int got;
    got = 0;
    seen = '0;
    mem_ready = 1;
    while (got < count) begin
      #1;
      if (mem_valid) begin
        if (mem_bank != mem_line[0]) $fatal(1, "command bank does not match line");
        if (seen[mem_entry]) $fatal(1, "entry %0d sent twice", mem_entry);
        seen[mem_entry] = 1;
        got++;
      end
      @(negedge clk);
    end
    mem_ready = 0;
  endtask

  task automatic refill(logic [1:0] entry, logic [511:0] data);
    refill_valid = 1; refill_entry = entry; refill_data = data;
    #1;
    if (!refill_ready || refill_violation) $fatal(1, "refill rejected");
    @(negedge clk);
    refill_valid = 0;
  endtask

  task automatic expect_response(logic [3:0] id, logic [511:0] data);
    #1;
    if (!resp_valid || resp_id != id || resp_data != data) $fatal(1, "response not held or misrouted");
  endtask

  initial begin
    logic [3:0] seen;
    logic [1:0] entry_a, entry_b;
    int got;

    // VP-MSHR-01: four distinct lines allocate, the fifth stalls.
    reset_dut();
    for (int i = 0; i < 4; i++) request(4'(i), 32'h1000 + 32'(i * 64), 1);
    request(4'd4, 32'h1100, 0);
    drain_commands(4, seen);
    if (seen != 4'b1111) $fatal(1, "allocated entries are not unique");
    $display("CHECK VP-MSHR-01 CP-01 PASS");

    // VP-MSHR-07: a refill to another entry while the response stalls keeps the held destination and data.
    reset_dut();
    request(4'd1, 32'h1000, 1);
    request(4'd2, 32'h1040, 1);
    got = 0;
    mem_ready = 1;
    while (got < 2) begin
      #1;
      if (mem_valid) begin
        if (mem_line == 26'h40) entry_a = mem_entry;
        else if (mem_line == 26'h41) entry_b = mem_entry;
        else $fatal(1, "unexpected command line");
        got++;
      end
      @(negedge clk);
    end
    mem_ready = 0;
    refill(entry_a, 512'hAAAA);
    while (!resp_valid) @(negedge clk);
    refill(entry_b, 512'hBBBB);
    repeat (2) begin
      expect_response(4'd1, 512'hAAAA);
      @(negedge clk);
    end
    resp_ready = 1;
    expect_response(4'd1, 512'hAAAA);
    @(negedge clk);
    expect_response(4'd2, 512'hBBBB);
    @(negedge clk);
    resp_ready = 0;
    $display("CHECK VP-MSHR-07 CP-01 PASS");
    $finish;
  end

  initial begin
    #4000;
    $fatal(1, "timeout");
  end
endmodule
