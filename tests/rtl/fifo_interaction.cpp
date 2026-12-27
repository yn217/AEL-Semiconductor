#include "Vsync_fifo.h"
#include "verilated.h"
#include "fifo_interaction_steps.h"
#include <iostream>
#if __has_include("Vsync_fifo___024root.h")
#include "Vsync_fifo___024root.h"
#define INTERNAL(name) dut.rootp->sync_fifo__DOT__##name
#else
#define INTERNAL(name) dut.sync_fifo__DOT__##name
#endif

static void edge(Vsync_fifo& dut, int rst, int wr, int rd) {
    dut.clk = 0; dut.rst_n = rst; dut.wr_en = wr; dut.rd_en = rd;
    dut.wr_data = 42; dut.eval(); dut.clk = 1; dut.eval();
    dut.clk = 0; dut.eval();
}

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    const char* previous = "";
    Vsync_fifo dut;
    for (const auto& step : interaction_steps) {
        if (std::string(previous) != step.case_id) {
            edge(dut, 0, 0, 0);
            for (int i = 0; i < FIFO_DEPTH; ++i) edge(dut, 1, 1, 0);
            previous = step.case_id;
        }
        dut.clk = 0; dut.rst_n = step.rst; dut.wr_en = step.wr; dut.rd_en = step.rd; dut.eval();
        const int pre = INTERNAL(occupancy), ptr = INTERNAL(wr_ptr);
        const int wa = dut.wr_accept, ra = dut.rd_accept;
        dut.clk = 1; dut.eval();
        const int post = INTERNAL(occupancy), valid = dut.rd_valid, changed = ptr != INTERNAL(wr_ptr);
        std::cout << "OBS " << step.case_id << ' ' << step.step_id << ' ' << pre << ' '
                  << wa << ' ' << ra << ' ' << post << ' ' << valid << ' ' << changed << '\n';
    }
    dut.final();
}
