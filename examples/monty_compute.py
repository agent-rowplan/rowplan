"""Run the original sum-of-squares example with the optional compute extra."""
from rowplan.compute import compute


def example():
    return compute("sum(row['n'] ** 2 for row in data)", [{"n": 3}, {"n": 4}])


if __name__ == "__main__":
    print(example())
