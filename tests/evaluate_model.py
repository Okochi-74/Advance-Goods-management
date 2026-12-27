"""Isolation Forest on SYNTHETIC labelled sales. Not evidence of real-shop accuracy."""
import random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))
from app.engine import outliers
P, R = [], []
for seed in range(10):
    g = random.Random(seed)
    X = [[g.randint(1, 5), g.uniform(0, .1), g.randint(100, 2000), g.randint(9, 20)] for _ in range(950)]
    X += [[g.randint(8, 30), g.uniform(.2, .6), g.randint(2000, 9000), g.choice([1, 2, 3, 23])] for _ in range(50)]
    flags = outliers(X); tp = sum(flags[950:])
    P.append(tp / max(sum(flags), 1)); R.append(tp / 50)
print(f"precision={sum(P)/10:.3f} recall={sum(R)/10:.3f}")
