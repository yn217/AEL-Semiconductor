// Port-trace bench for the independent L2 MSHR oracle (L35, REM-049).
// This bench only drives stimulus and prints port values; it holds no expected
// values. tests/l2_mshr_oracle.py judges the trace from the ports alone.
//
// One "E" line per clock edge, sampled before the edge's register updates:
//   E <cycle> <rst_n> <req_valid> <req_ready> <req_id> <req_addr>
//     <mem_valid> <mem_ready> <mem_entry> <mem_line> <mem_bank>
//     <refill_valid> <refill_ready> <refill_entry> <refill_data> <refill_violation>
//     <resp_valid> <resp_ready> <resp_id> <resp_data>
// Scenario from plusargs: +SCN=mix|full|merge|cmdstall|respstall|reset|violation +SEED=<n>
`timescale 1ns/100ps
module l2_mshr_trace_tb;
  localparam int N = 4, ID_W = 4, ADDR_W = 32, DATA_W = 512, E_W = 2, LINE_W = 26;

  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;

  logic req_valid = 0, req_ready, mem_valid, mem_ready = 0, mem_bank;
  logic refill_valid = 0, refill_ready, refill_violation, resp_valid, resp_ready = 0;
  logic [ID_W-1:0] req_id = '0, resp_id;
  logic [ADDR_W-1:0] req_addr = '0;
  logic [E_W-1:0] mem_entry, refill_entry = '0;
  logic [LINE_W-1:0] mem_line;
  logic [DATA_W-1:0] refill_data = '0, resp_data;

  l2_mshr #(.N(N), .ID_W(ID_W), .ADDR_W(ADDR_W), .DATA_W(DATA_W)) dut (.*);

  string scn = "mix";
  int seed = 1, cycle = 0;
  int req_pct = 60, mem_ready_pct = 70, refill_pct = 50, resp_ready_pct = 70, pool = 6;
  bit inject_unknown = 0;

  always @(posedge clk) begin
    $display("E %0d %0d %0d %0d %h %h %0d %0d %0d %h %0d %0d %0d %0d %h %0d %0d %0d %h %h",
             cycle, rst_n, req_valid, req_ready, req_id, req_addr,
             mem_valid, mem_ready, mem_entry, mem_line, mem_bank,
             refill_valid, refill_ready, refill_entry, refill_data, refill_violation,
             resp_valid, resp_ready, resp_id, resp_data);
    cycle++;
  end

  // Handshakes seen at the edge, used by the models at the next negedge.
  logic req_hs, mem_hs, resp_hs;
  logic [E_W-1:0] mem_hs_entry;
  logic [LINE_W-1:0] mem_hs_line;
  logic [ID_W-1:0] resp_hs_id;
  always @(posedge clk) begin
    req_hs = rst_n && req_valid && req_ready;
    mem_hs = rst_n && mem_valid && mem_ready;
    mem_hs_entry = mem_entry;
    mem_hs_line = mem_line;
    resp_hs = rst_n && resp_valid && resp_ready;
    resp_hs_id = resp_id;
  end

  // Requester: in-flight IDs stay unique (environment contract, section 2).
  bit id_busy [16];
  int outstanding [$];                  // entries with a command accepted and no refill yet
  logic [LINE_W-1:0] cmd_line [N];
  int refill_wait = 0;

  function automatic logic [ADDR_W-1:0] pick_addr();
    // Lines 0..pool-1 of a small set; 0/2/4 share bank 0, 1/3/5 bank 1.
    int k = $urandom_range(0, pool - 1);
    return {LINE_W'(32'h100 + k), 6'($urandom_range(0, 63))};
  endfunction

  task automatic clear_models();
    for (int i = 0; i < 16; i++) id_busy[i] = 0;
    outstanding.delete();
    req_valid = 0; refill_valid = 0; resp_ready = 0; mem_ready = 0;
    req_hs = 0; mem_hs = 0; resp_hs = 0; refill_wait = 0;
  endtask

  always @(negedge clk) if (rst_n) begin
    // requests: hold until accepted
    if (req_hs) req_valid = 0;
    if (resp_hs) id_busy[resp_hs_id] = 0;
    if (!req_valid && $urandom_range(99) < req_pct) begin
      automatic int id = -1;
      for (int k = 0; k < 16; k++) begin
        automatic int c = (k + int'($urandom_range(0, 15))) % 16;
        if (id < 0 && !id_busy[c]) id = c;
      end
      if (id >= 0) begin
        id_busy[id] = 1;
        req_valid = 1;
        req_id = ID_W'(id);
        req_addr = pick_addr();
      end
    end
    // memory: accept commands, return whole-line refills later, one per clock
    if (mem_hs) begin
      outstanding.push_back(int'(mem_hs_entry));
      cmd_line[mem_hs_entry] = mem_hs_line;
    end
    mem_ready = ($urandom_range(99) < mem_ready_pct);
    refill_valid = 0;
    if (inject_unknown && cycle > 200 && outstanding.size() < N) begin
      // VP-MSHR-04 environment violation: refill for an entry with no accepted command.
      for (int e = 0; e < N; e++)
        if (!refill_valid && !(e inside {outstanding})) begin
          refill_valid = 1;
          refill_entry = E_W'(e);
          refill_data = {16{32'hDEAD_0000 | 32'(e)}};
        end
      inject_unknown = 0;
    end else if (outstanding.size() > 0 && $urandom_range(99) < refill_pct) begin
      automatic int k = $urandom_range(0, outstanding.size() - 1);
      automatic int e = outstanding[k];
      outstanding.delete(k);
      refill_valid = 1;
      refill_entry = E_W'(e);
      refill_data = {16{32'(cmd_line[e]) ^ $urandom}};
    end
    resp_ready = ($urandom_range(99) < resp_ready_pct);
  end

  task automatic pulse_reset(int hold);
    @(negedge clk);
    rst_n = 0;
    clear_models();
    repeat (hold) @(negedge clk);
    rst_n = 1;
  endtask

  initial begin
    void'($value$plusargs("SCN=%s", scn));
    void'($value$plusargs("SEED=%d", seed));
    void'($urandom(seed));
    clear_models();
    repeat (3) @(negedge clk);
    rst_n = 1;
    case (scn)
      "mix":       begin end
      "full":      begin req_pct = 90; pool = 12; refill_pct = 15; end           // VP-MSHR-01/04/08
      "merge":     begin req_pct = 90; pool = 3; refill_pct = 20; end            // VP-MSHR-02/03/06/09
      "cmdstall":  begin req_pct = 80; mem_ready_pct = 10; end                    // VP-MSHR-05
      "respstall": begin req_pct = 80; resp_ready_pct = 10; refill_pct = 70; end  // VP-MSHR-07
      "reset":     begin req_pct = 80; pool = 5; end                              // VP-MSHR-10
      "violation": begin inject_unknown = 1; end                                  // unknown refill
      default: $fatal(1, "unknown scenario");
    endcase
    if (scn == "reset")
      for (int k = 0; k < 12; k++) begin
        repeat ($urandom_range(5, 40)) @(negedge clk);
        pulse_reset($urandom_range(1, 3));
      end
    repeat (600) @(negedge clk);
    // drain: no new requests, everything answered
    req_pct = 0; mem_ready_pct = 100; refill_pct = 100; resp_ready_pct = 100;
    repeat (80) @(negedge clk);
    $display("END %0d", cycle);
    $finish;
  end
endmodule
