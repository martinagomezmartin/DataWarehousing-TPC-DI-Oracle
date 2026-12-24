"""Draw the benchmark charts from results/benchmark.csv.

Run from the root of the repository:

    python -m python.benchmark.plot_benchmark
"""

import csv

import matplotlib.pyplot as plt


def read_results():
    """Read the CSV file. If a scale factor has several runs, keep the last one."""
    results = {}
    with open("results/benchmark.csv") as file:
        for row in csv.DictReader(file):
            results[int(row["scale_factor"])] = row
    return results


def draw_chart(results, column, divide_by, y_label, file_name):
    """Draw one line chart with the scale factor on the x axis."""
    x_values = sorted(results)
    y_values = [float(results[x][column]) / divide_by for x in x_values]

    figure, axis = plt.subplots(figsize=(5, 3.2))
    axis.plot(x_values, y_values, color="#2a78d6", linewidth=2, marker="o")

    # Write the value above each point.
    for x, y in zip(x_values, y_values):
        axis.annotate(f"{y:,.0f}", (x, y), xytext=(0, 8),
                      textcoords="offset points", ha="center", fontsize=9)

    axis.set_xlabel("Scale factor")
    axis.set_ylabel(y_label)
    axis.set_xticks(x_values)
    axis.set_xlim(0, 33)
    axis.set_ylim(0, max(y_values) * 1.2)
    axis.spines[["top", "right"]].set_visible(False)

    figure.tight_layout()
    figure.savefig(f"results/{file_name}")
    plt.close(figure)
    print(f"results/{file_name} saved")


def main():
    results = read_results()
    draw_chart(results, "seconds_historical", 1, "Historical Load (seconds)", "time.pdf")
    draw_chart(results, "T_H", 1000, "Thousand rows per second", "throughput.pdf")
    draw_chart(results, "TPC_DI_RPS", 1, "TPC_DI_RPS", "score.pdf")


if __name__ == "__main__":
    main()