// Independent cycle scoreboard for the synchronous FIFO fixture.
#include "Vsync_fifo.h"
#include "verilated.h"
#include <array>
#include <cstdint>
#include <cstdlib>
#include <deque>
#include <iostream>
#include <stdexcept>
#include <string>
#if VM_COVERAGE
#include "verilated_cov.h"
#endif

#if __has_include("Vsync_fifo___024root.h")
#include "Vsync_fifo___024root.h"
#define DUT_INTERNAL(name) dut.rootp->sync_fifo__DOT__##name
#else
#define DUT_INTERNAL(name) dut.sync_fifo__DOT__##name
#endif

class Bench {
    Vsync_fifo dut;
    std::deque<uint32_t> queue;
    unsigned wp = 0, rp = 0, cycle = 0;
    uint32_t data = 0;
    bool valid = false, initialized = false;
    std::string scenario;
    bool tracking = false;
    unsigned empty_read = 0, full_write = 0, full_both = 0, middle_both = 0;
    unsigned empty_both = 0, reset_busy = 0, write_wrap = 0, read_wrap = 0;
    unsigned reads = 0, idle_after_read = 0, consecutive_full = 0, max_full = 0;

    void check(bool ok, const char* what) {
        if (!ok) throw std::runtime_error(scenario + " cycle " + std::to_string(cycle) + ": " + what);
    }
public:
    void begin(const char* name) {
        scenario = name;
        tracking = false;
        empty_read = full_write = full_both = middle_both = 0;
        empty_both = reset_busy = write_wrap = read_wrap = 0;
        reads = idle_after_read = consecutive_full = max_full = 0;
        step(false, true, true, 0);
        tracking = true;
    }
    void step(bool reset_n, bool wr, bool rd, uint32_t value) {
        ++cycle;
        dut.clk = 0; dut.rst_n = reset_n; dut.wr_en = wr; dut.rd_en = rd;
        dut.wr_data = value; dut.eval();
        const bool wa = reset_n && wr && queue.size() < 8;
        const bool ra = reset_n && rd && !queue.empty();
        if (tracking) {
            const auto size = queue.size();
            empty_read += reset_n && size == 0 && rd;
            full_write += reset_n && size == 8 && wr;
            full_both += reset_n && size == 8 && wr && rd;
            middle_both += reset_n && size > 0 && size < 8 && wr && rd;
            empty_both += reset_n && size == 0 && wr && rd;
            reset_busy += !reset_n && size > 0;
            write_wrap += wa && wp == 7;
            read_wrap += ra && rp == 7;
            reads += ra;
            idle_after_read += reset_n && !ra && valid;
            consecutive_full = reset_n && size == 8 && wr && !rd ? consecutive_full + 1 : 0;
            if (consecutive_full > max_full) max_full = consecutive_full;
        }
        if (initialized) {
            check(bool(dut.wr_accept) == wa && bool(dut.rd_accept) == ra, "acceptance");
            check(bool(dut.full) == (queue.size() == 8) && bool(dut.empty) == queue.empty(), "flags");
        }
        std::array<uint32_t, 8> memory;
        for (unsigned i = 0; i < 8; ++i) memory[i] = DUT_INTERNAL(mem)[i];
        const unsigned old_wp = wp;
        if (!reset_n) {
            queue.clear(); wp = rp = 0; valid = false; data = 0;
        } else {
            valid = ra;
            if (ra) { data = queue.front(); queue.pop_front(); rp = (rp + 1) % 8; }
            if (wa) { queue.push_back(value); wp = (wp + 1) % 8; }
        }
        dut.clk = 1; dut.eval();
        check(DUT_INTERNAL(occupancy) == queue.size(), "occupancy");
        check(DUT_INTERNAL(wr_ptr) == wp && DUT_INTERNAL(rd_ptr) == rp, "pointers");
        check(bool(dut.rd_valid) == valid && uint32_t(dut.rd_data) == data, "registered response");
        check(bool(dut.full) == (queue.size() == 8) && bool(dut.empty) == queue.empty(), "post flags");
        for (unsigned i = 0; i < 8; ++i)
            check(uint32_t(DUT_INTERNAL(mem)[i]) == (wa && i == old_wp ? value : memory[i]),
                  "physical memory write");
        initialized = true;
        dut.clk = 0; dut.eval();
    }
    void fill(unsigned n) { for (unsigned i = 0; i < n; ++i) step(true, true, false, 0x100 + i); }
    void pass() {
        // A passing scoreboard alone does not prove that the intended stimulus
        // reached its boundary condition. Check the observed pre-edge events.
        bool reached = false;
        if (scenario == "VP-FIFO-001-01") reached = reads >= 3;
        else if (scenario == "VP-FIFO-002-01") reached = empty_read > 0;
        else if (scenario == "VP-FIFO-003-01") reached = full_write > 0 && full_both == 0;
        else if (scenario == "VP-FIFO-003-02") reached = max_full >= 3;
        else if (scenario == "VP-FIFO-003-03") reached = full_both > 0;
        else if (scenario == "VP-FIFO-004-01") reached = middle_both > 0;
        else if (scenario == "VP-FIFO-005-01") reached = reset_busy > 0;
        else if (scenario == "VP-FIFO-005-02") reached = reset_busy > 0 && reads > 0;
        else if (scenario == "VP-FIFO-006-01") reached = write_wrap > 0 && read_wrap > 0;
        else if (scenario == "VP-FIFO-007-01") reached = empty_both > 0;
        else if (scenario == "VP-FIFO-007-02") reached = full_write > 0 && middle_both == 0;
        else if (scenario == "VP-FIFO-008-01") reached = reads > 0 && idle_after_read > 0;
        check(reached, "scenario stimulus not reached");
        std::cout << "CASE_PASS " << scenario << "\n";
    }
    void finish() {
        dut.final();
#if VM_COVERAGE
        if (const char* path = std::getenv("SAEL_COVERAGE_FILE")) VerilatedCov::write(path);
#endif
    }
};

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    try {
        Bench b;
        b.begin("VP-FIFO-001-01"); b.fill(3);
        for (int i = 0; i < 3; ++i) b.step(true, false, true, 0);
        b.pass();
        b.begin("VP-FIFO-002-01"); b.step(true, false, true, 0); b.pass();
        b.begin("VP-FIFO-003-01"); b.fill(8); b.step(true, true, false, 0xabc); b.pass();
        b.begin("VP-FIFO-003-02"); b.fill(8);
        for (int i = 0; i < 3; ++i) b.step(true, true, false, 0xabc + i);
        b.pass();
        b.begin("VP-FIFO-003-03"); b.fill(8); b.step(true, true, true, 0xabc); b.pass();
        b.begin("VP-FIFO-004-01"); b.fill(3); b.step(true, true, true, 0xabc); b.pass();
        b.begin("VP-FIFO-005-01"); b.fill(3); b.step(false, true, true, 0xabc); b.pass();
        b.begin("VP-FIFO-005-02"); b.fill(8); b.step(false, true, true, 0);
        b.step(true, true, false, 0xabc); b.step(true, false, true, 0); b.pass();
        b.begin("VP-FIFO-006-01"); b.fill(1);
        for (int i = 0; i < 20; ++i) b.step(true, true, true, 0x200 + i);
        b.step(true, false, true, 0); b.pass();
        b.begin("VP-FIFO-007-01"); b.step(true, true, true, 0xabc); b.pass();
        b.begin("VP-FIFO-007-02"); b.fill(7); b.step(true, true, false, 0xabc);
        b.step(true, true, false, 0xdef); b.pass();
        b.begin("VP-FIFO-008-01"); b.fill(1); b.step(true, false, true, 0);
        b.step(true, false, false, 0); b.pass();
        b.finish();
    } catch (const std::exception& error) {
        std::cerr << "FAIL " << error.what() << "\n";
        return 1;
    }
    return 0;
}
