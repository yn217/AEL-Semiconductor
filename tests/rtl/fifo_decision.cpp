// Uses the table values supplied by the runner; independent review is not yet recorded.
#define main fifo_scoreboard_main
#include "fifo_verilator.cpp"
#undef main
#include "fifo_decision_rows.h"

static void edge(Vsync_fifo& dut, bool rst, bool wr, bool rd, uint32_t data) {
    dut.clk = 0; dut.rst_n = rst; dut.wr_en = wr; dut.rd_en = rd;
    dut.wr_data = data; dut.eval(); dut.clk = 1; dut.eval();
    dut.clk = 0; dut.eval();
}

// Record sampled acceptance and registered response for the independent data oracle.
static void data_edge(Vsync_fifo& dut, int cycle, bool rst, bool wr, bool rd, uint32_t data) {
    dut.clk = 0; dut.rst_n = rst; dut.wr_en = wr; dut.rd_en = rd;
    dut.wr_data = data; dut.eval();
    const int wa = dut.wr_accept, ra = dut.rd_accept;
    dut.clk = 1; dut.eval();
    std::cout << "DATA_OBS " << cycle << ' ' << rst << ' ' << wr << ' ' << rd << ' '
              << data << ' ' << wa << ' ' << ra << ' ' << int(dut.rd_valid) << ' ' << dut.rd_data << '\n';
    dut.clk = 0; dut.eval();
}

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    for (const auto& row : decision_rows) {
        Vsync_fifo dut;
        edge(dut, false, false, false, 0);
        for (int i = 0; i < row.pre; ++i) edge(dut, true, true, false, 0x100 + i);
        const int pre = DUT_INTERNAL(occupancy);
        if (pre != row.pre) {
            std::cerr << "FAIL " << row.id << " pre state\n"; return 1;
        }
        dut.clk = 0; dut.rst_n = row.rst; dut.wr_en = row.wr; dut.rd_en = row.rd; dut.eval();
        const int wa = dut.wr_accept, ra = dut.rd_accept;
        dut.clk = 1; dut.eval();
        const int post = DUT_INTERNAL(occupancy), valid = dut.rd_valid;
        std::cout << "ROW_OBS " << row.id << ' ' << row.rst << ' ' << pre << ' '
                  << row.wr << ' ' << row.rd << ' ' << wa << ' ' << ra << ' '
                  << post << ' ' << valid << '\n';
        if (wa != row.wa || ra != row.ra) {
            std::cerr << "FAIL " << row.id << " acceptance\n"; return 1;
        }
        if (post != row.post || valid != row.valid) {
            std::cerr << "FAIL " << row.id << " post state\n"; return 1;
        }
        dut.final();
        std::cout << "ROW_PASS " << row.id << '\n';
    }
    // CP-01 checks data order independently of the valid signal.
    Vsync_fifo dut;
    int data_cycle = 0;
    data_edge(dut, data_cycle++, false, false, false, 0);
    if (dut.rd_data != 0) {
        std::cerr << "FAIL VP-FIFO-005-01 CP-02 reset data\n"; return 1;
    }
    for (uint32_t value : {0x11u, 0x22u, 0x33u}) data_edge(dut, data_cycle++, true, true, false, value);
    for (uint32_t expected : {0x11u, 0x22u, 0x33u}) {
        data_edge(dut, data_cycle++, true, false, true, 0);
        if (!dut.rd_valid) { std::cerr << "FAIL VP-FIFO-001-01 CP-02 valid\n"; return 1; }
        if (dut.rd_data != expected) {
            std::cerr << "FAIL VP-FIFO-001-01 CP-01 data order\n"; return 1;
        }
    }
    data_edge(dut, data_cycle++, true, false, false, 0);
    if (dut.rd_valid || dut.rd_data != 0x33u) {
        std::cerr << "FAIL VP-FIFO-008-01 CP-02 data hold\n"; return 1;
    }
    data_edge(dut, data_cycle++, false, true, true, 0x44u);
    if (dut.rd_valid || dut.rd_data != 0) {
        std::cerr << "FAIL VP-FIFO-005-01 CP-02 reset data\n"; return 1;
    }
    data_edge(dut, data_cycle++, true, false, false, 0);
    data_edge(dut, data_cycle++, true, true, false, 0x55u);
    data_edge(dut, data_cycle++, true, false, true, 0);
    if (!dut.rd_valid || dut.rd_data != 0x55u) {
        std::cerr << "FAIL VP-FIFO-005-02 CP-01 reset recovery data\n"; return 1;
    }
    dut.final();
    std::cout << "CP_PASS VP-FIFO-001-01 CP-01\n";
    return fifo_scoreboard_main(argc, argv);
}
