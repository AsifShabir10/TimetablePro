# Linux, WSL or MSYS2. On Windows with Microsoft MPI use build_windows.bat instead.
MPICXX = mpic++
CXX = g++
CXXFLAGS = -O2 -std=c++17 -Wall -Wextra
HEADERS = model.hpp annealer.hpp output.hpp

all: timetable_engine serial_engine

timetable_engine: timetable_engine.cpp $(HEADERS)
	$(MPICXX) $(CXXFLAGS) timetable_engine.cpp -o $@

serial_engine: serial_engine.cpp $(HEADERS)
	$(CXX) $(CXXFLAGS) serial_engine.cpp -o $@

test_engine: test_engine.cpp $(HEADERS)
	$(CXX) $(CXXFLAGS) test_engine.cpp -o $@

clean:
	rm -f timetable_engine serial_engine test_engine *.exe
