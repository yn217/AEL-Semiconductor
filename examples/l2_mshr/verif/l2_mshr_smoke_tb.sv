// Minimal smoke bench for the M5 L2 MSHR evaluation fixture.
// Not the independent gold. The oracle keeps a line -> entry map, waiter FIFOs,
// command-sent flags and a response ledger built from external handshakes only;
// it does not copy the RTL's lookup or priority choice. It checks the condition
// table (allocate / merge / stall), one memory command per line with held
// payload, refill to response routing in waiter order with held payload, and
// reset in each entry state (VP-MSHR-01..10 at smoke depth), plus one directed
// refill to an unknown entry.
`timescale 1ns/100ps
module l2_mshr_smoke_tb;
  localparam int N = 4, WAITERS = 2, ID_W = 4, ADDR_W = 32, DATA_W = 512, LINE_W = 26;

  logic clk = 0, rst_n = 0;
  always #5 clk = ~clk;

  logic req_valid, req_ready, mem_valid, mem_ready, mem_bank;
  logic refill_valid, refill_ready, refill_violation, resp_valid, resp_ready;
  logic [ID_W-1:0] req_id, resp_id;
  logic [ADDR_W-1:0] req_addr;
  logic [1:0] mem_entry, refill_entry;
  logic [LINE_W-1:0] mem_line;
  logic [DATA_W-1:0] refill_data, resp_data;

  l2_mshr dut (.*);

  int errors = 0;
  task automatic fail(string msg);
    errors++;
    $display("FAIL t=%0t %s", $time, msg);
  endtask

  // Small line pool so that requests collide. Lines 0x10/0x12/0x14 share bank 0,
  // 0x11/0x13/0x15 share bank 1.
  localparam int POOL = 6;
  function automatic logic [LINE_W-1:0] pool_line(int k);
    return LINE_W'(32'h10 + k);
  endfunction
  function automatic logic [DATA_W-1:0] line_data(logic [LINE_W-1:0] l, int epoch);
    return {16{32'(l) ^ (32'(epoch) << 16)}};
  endfunction

  // ---------------- oracle ----------------
  // Per line in the pool: 0 none, 1 waiting refill, 2 responding.
  int o_state [POOL];
  bit o_sent [POOL];
  int o_entry [POOL];            // learned from the memory command
  logic [ID_W-1:0] o_wait [POOL][WAITERS];   // waiter FIFO, oldest first
  int o_nw [POOL];
  logic [DATA_W-1:0] o_data [POOL];
  bit id_busy [16];
  int o_busy_lines;

  function automatic int line_index(logic [LINE_W-1:0] l);
    for (int k = 0; k < POOL; k++) if (pool_line(k) == l) return k;
    return -1;
  endfunction
  function automatic int entry_line(int e);
    for (int k = 0; k < POOL; k++) if (o_state[k] != 0 && o_sent[k] && o_entry[k] == e) return k;
    return -1;
  endfunction

  // ---------------- environment models ----------------
  bit gen_enable = 1;
  int req_k;                     // pool index of the presented request
  logic [ID_W-1:0] req_id_q;
  bit req_on;
  // memory: accepted commands waiting to be refilled
  int mq_entry [$];
  logic [LINE_W-1:0] mq_line [$];
  int mq_age [$];
  int epoch = 1;
  bit inject_bad_refill;
  int bad_refill_entry;

  // coverage
  int cov_full_stall, cov_merge_full, cov_waiter_full_stall, cov_same_bank, cov_cmd_stall_req,
      cov_merge_refill, cov_resp_stall_refill, cov_free_full_stall, cov_resp_line_stall,
      cov_alloc, cov_merge, responses, violations;
  int cov_reset [3];

  bit mem_stalled, resp_stalled;
  int mem_stalled_entry;
  logic [LINE_W-1:0] mem_stalled_line;
  logic [ID_W-1:0] resp_stalled_id;
  logic [DATA_W-1:0] resp_stalled_data;

  function automatic void reset_models();
    for (int k = 0; k < POOL; k++) begin
      o_state[k] = 0; o_sent[k] = 0; o_nw[k] = 0;
    end
    for (int i = 0; i < 16; i++) id_busy[i] = 0;
    o_busy_lines = 0;
    req_on = 0;
    mq_entry.delete(); mq_line.delete(); mq_age.delete();
    mem_stalled = 0; resp_stalled = 0;
    epoch++;
  endfunction

  function automatic int free_id();
    int start = $urandom_range(0, 15);
    for (int i = 0; i < 16; i++) if (!id_busy[(start + i) % 16]) return (start + i) % 16;
    return -1;
  endfunction

  // Drive inputs between edges.
  always @(negedge clk) begin
    if (!rst_n) begin
      req_valid = 0; mem_ready = 0; refill_valid = 0; resp_ready = 0;
    end else begin
      // Requester: a presented request is held until accepted.
      if (!req_on && gen_enable && $urandom_range(0, 2) != 0) begin
        int id;
        id = free_id();
        if (id >= 0) begin
          req_on = 1;
          req_k = $urandom_range(0, POOL - 1);
          req_id_q = ID_W'(id);
        end
      end
      req_valid = req_on;
      req_id = req_id_q;
      req_addr = {pool_line(req_k), 6'(req_k * 4)};
      mem_ready = $urandom_range(0, 2) == 0;
      // Memory: one refill per clock, any order, after a short delay.
      refill_valid = 0;
      if (inject_bad_refill) begin
        refill_valid = 1;
        refill_entry = 2'(bad_refill_entry);
        refill_data = '1;
      end else if (mq_entry.size() != 0 && $urandom_range(0, 1) == 0) begin
        int q;
        q = $urandom_range(0, mq_entry.size() - 1);
        if (mq_age[q] > 1) begin
          refill_valid = 1;
          refill_entry = 2'(mq_entry[q]);
          refill_data = line_data(mq_line[q], epoch);
        end
      end
      resp_ready = $urandom_range(0, 2) != 0;
    end
  end

  always @(posedge clk) begin
    bit req_hs, mem_hs, refill_hs, resp_hs, expect_accept;
    int k, rk, busy_same_bank [2];
    if (!rst_n) begin
      if (req_ready || mem_valid || refill_ready || resp_valid) fail("handshake signal active during reset");
    end else begin
      req_hs = req_valid && req_ready;
      mem_hs = mem_valid && mem_ready;
      refill_hs = refill_valid && refill_ready;
      resp_hs = resp_valid && resp_ready;

      // ---- payload hold while stalled (VP-MSHR-05/07) ----
      if (mem_stalled && (!mem_valid || int'(mem_entry) != mem_stalled_entry || mem_line != mem_stalled_line))
        fail("memory command selection or payload changed before acceptance");
      if (resp_stalled && (!resp_valid || resp_id != resp_stalled_id || resp_data != resp_stalled_data))
        fail("response destination or data changed before acceptance");
      mem_stalled = mem_valid && !mem_ready;
      mem_stalled_entry = int'(mem_entry);
      mem_stalled_line = mem_line;
      resp_stalled = resp_valid && !resp_ready;
      resp_stalled_id = resp_id;
      resp_stalled_data = resp_data;

      // ---- request decision against the pre-edge oracle (section 4) ----
      if (req_valid) begin
        k = req_k;
        if (o_state[k] == 1) expect_accept = o_nw[k] < WAITERS;
        else if (o_state[k] == 2) expect_accept = 0;
        else expect_accept = o_busy_lines < N;
        if (req_ready != expect_accept)
          fail($sformatf("request to line %0d: ready=%0d, condition table expects %0d",
                         k, req_ready, expect_accept));
        // coverage of the condition rows
        if (o_state[k] == 0 && o_busy_lines == N) cov_full_stall++;
        if (o_state[k] == 1 && o_nw[k] < WAITERS && o_busy_lines == N) cov_merge_full++;
        if (o_state[k] == 1 && o_nw[k] == WAITERS && o_busy_lines < N) cov_waiter_full_stall++;
        if (o_state[k] == 2) cov_resp_line_stall++;
        if (o_state[k] == 0 && o_busy_lines == N && resp_hs) begin
          rk = -1;
          for (int j = 0; j < POOL; j++)
            if (o_state[j] == 2 && o_nw[j] == 1 && o_wait[j][0] == resp_id) rk = j;
          if (rk >= 0) cov_free_full_stall++;
        end
      end
      busy_same_bank[0] = 0; busy_same_bank[1] = 0;
      for (int j = 0; j < POOL; j++) if (o_state[j] != 0) busy_same_bank[j % 2]++;
      if (busy_same_bank[0] > 1 || busy_same_bank[1] > 1) cov_same_bank++;
      if (mem_valid && !mem_ready && req_hs) cov_cmd_stall_req++;
      if (resp_valid && !resp_ready && refill_hs) cov_resp_stall_refill++;

      // ---- memory command (REQ-MSHR-004) ----
      if (mem_valid) begin
        k = line_index(mem_line);
        if (k < 0 || o_state[k] != 1 || o_sent[k]) fail("memory command for a line that is not waiting to send");
        else if (mem_bank != mem_line[0]) fail("memory command bank is not the line's low bit");
        else if (entry_line(int'(mem_entry)) >= 0) fail("memory command reuses an entry of another line");
      end
      if (mem_hs && k >= 0) begin
        o_sent[k] = 1;
        o_entry[k] = int'(mem_entry);
        mq_entry.push_back(int'(mem_entry));
        mq_line.push_back(mem_line);
        mq_age.push_back(0);
      end
      foreach (mq_age[q]) mq_age[q]++;

      // ---- response (REQ-MSHR-005), checked before this edge's refill ----
      if (resp_valid) begin
        bit found;
        found = 0;
        for (int j = 0; j < POOL; j++)
          if (o_state[j] == 2 && o_nw[j] != 0 && o_wait[j][0] == resp_id) begin
            found = 1;
            if (resp_data != o_data[j]) fail("response data is not the line's refill data");
            if (resp_hs) begin
              o_wait[j][0] = o_wait[j][1];
              o_nw[j]--;
              id_busy[resp_id] = 0;
              responses++;
              if (o_nw[j] == 0) begin
                o_state[j] = 0;
                o_busy_lines--;
              end
            end
          end
        if (!found) fail($sformatf("response to ID %0d that is not the next waiter of a responding line", resp_id));
      end

      // ---- refill (REQ-MSHR-004/005/006) ----
      if (refill_hs) begin
        int e, j;
        bit ok;
        e = int'(refill_entry);
        j = entry_line(e);
        ok = j >= 0 && o_state[j] == 1;
        if (refill_violation == ok) fail("refill violation flag does not match the environment");
        if (!ok) violations++;
        else begin
          int q;
          if (req_hs && req_k == j) cov_merge_refill++;
          o_state[j] = 2;
          o_data[j] = refill_data;
          for (q = 0; q < mq_entry.size(); q++) if (mq_entry[q] == e) break;
          mq_entry.delete(q); mq_line.delete(q); mq_age.delete(q);
        end
      end else if (refill_violation) fail("refill violation without a refill");

      // ---- request acceptance, applied to the post-edge oracle ----
      if (req_hs) begin
        k = req_k;
        if (o_state[k] == 0) begin
          o_state[k] = 1;
          o_sent[k] = 0;
          o_busy_lines++;
          cov_alloc++;
        end else cov_merge++;
        o_wait[k][o_nw[k]] = req_id;   // a merge on the refill edge also joins (REQ-MSHR-006)
        o_nw[k]++;
        id_busy[req_id] = 1;
        req_on = 0;
      end
    end
  end

  // Reset while some line is in the given state (VP-MSHR-10).
  task automatic reset_when(int which);
    int guard;
    bit hit;
    guard = 0;
    hit = 0;
    while (!hit && guard < 5000) begin
      @(negedge clk);
      for (int j = 0; j < POOL; j++)
        if ((which == 0 && o_state[j] == 1 && !o_sent[j]) || (which == 1 && o_state[j] == 1 && o_sent[j])
            || (which == 2 && o_state[j] == 2)) hit = 1;
      guard++;
    end
    if (!hit) begin
      fail($sformatf("entry state %0d not reached for reset", which));
      return;
    end
    cov_reset[which]++;
    rst_n = 0;
    reset_models();
    repeat (2) @(negedge clk);
    rst_n = 1;
  endtask

  initial begin
    reset_models();
    inject_bad_refill = 0;
    req_valid = 0; mem_ready = 0; refill_valid = 0; resp_ready = 0;
    repeat (3) @(negedge clk);
    rst_n = 1;
    repeat (4000) @(posedge clk);
    for (int which = 0; which < 3; which++) begin
      reset_when(which);
      repeat (500) @(posedge clk);
    end
    gen_enable = 0;
    repeat (500) @(posedge clk);
    if (o_busy_lines != 0) fail("lines still busy after traffic stopped");

    // Directed: refill for an entry with no outstanding command (REQ-MSHR-004).
    @(negedge clk);
    bad_refill_entry = 2;
    inject_bad_refill = 1;
    @(negedge clk);
    inject_bad_refill = 0;
    repeat (20) @(posedge clk);
    if (violations != 1) fail("refill to an unknown entry was not flagged once");

    if (cov_full_stall == 0 || cov_merge_full == 0 || cov_waiter_full_stall == 0 || cov_same_bank == 0
        || cov_cmd_stall_req == 0 || cov_merge_refill == 0 || cov_resp_stall_refill == 0
        || cov_free_full_stall == 0 || cov_resp_line_stall == 0 || cov_reset[0] == 0
        || cov_reset[1] == 0 || cov_reset[2] == 0)
      fail("a minimum pattern was not exercised");
    $display("SUMMARY alloc=%0d merge=%0d responses=%0d full_stall=%0d merge_full=%0d waiter_full_stall=%0d same_bank=%0d cmd_stall_req=%0d merge_refill=%0d resp_stall_refill=%0d free_full_stall=%0d resp_line_stall=%0d resets=%0d/%0d/%0d violations=%0d errors=%0d",
             cov_alloc, cov_merge, responses, cov_full_stall, cov_merge_full, cov_waiter_full_stall,
             cov_same_bank, cov_cmd_stall_req, cov_merge_refill, cov_resp_stall_refill,
             cov_free_full_stall, cov_resp_line_stall, cov_reset[0], cov_reset[1], cov_reset[2],
             violations, errors);
    if (errors == 0) $display("PASS");
    else $fatal(1, "l2_mshr smoke test failed");
    $finish;
  end
endmodule
