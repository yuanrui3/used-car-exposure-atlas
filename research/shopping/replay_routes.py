"""Exact pairing and one-pair deletion checks for the four frozen routes."""

from itertools import combinations
from math import exp, log
from pathlib import Path
from statistics import median

import pandas as pd

ROOT = Path(__file__).resolve().parent
KEYS = ["family", "fuel", "drive", "transmission", "condition", "seller"]


def eligible_pairs(origin, destination):
    fields = KEYS + ["year", "odometer", "id"]
    pairs = origin[fields].reset_index().merge(
        destination[fields].reset_index(), on=KEYS, suffixes=("_a", "_b")
    )
    pairs["dy"] = abs(pairs.year_a - pairs.year_b)
    pairs["dm"] = abs(pairs.odometer_a - pairs.odometer_b)
    eligible = pairs[(pairs.dy <= 1) & (pairs.dm <= 10000)]
    return list(eligible.sort_values(["dy", "dm", "id_a", "id_b"]).itertuples())


def matchings(edges):
    # The frozen routes have only 5–7 eligible edges. Enumerate every disjoint
    # subset at the greedy count or above, including all tied alternatives.
    greedy = []
    used_a, used_b = set(), set()
    for edge in edges:
        if edge.index_a not in used_a and edge.index_b not in used_b:
            greedy.append(edge)
            used_a.add(edge.index_a)
            used_b.add(edge.index_b)

    def disjoint(group):
        return (len({e.index_a for e in group}) == len(group)
                and len({e.index_b for e in group}) == len(group))

    def cost(group):
        return sum(e.dy for e in group), sum(e.dm for e in group)

    fixed = [g for g in combinations(edges, len(greedy)) if disjoint(g)]
    largest = fixed
    for size in range(len(greedy) + 1, len(edges) + 1):
        candidates = [g for g in combinations(edges, size) if disjoint(g)]
        if not candidates:
            break
        largest = candidates
    # Combinations follow the original price-blind edge order for exact ties.
    return [
        ("greedy", tuple(greedy), fixed),
        ("optimal_fixed", min(fixed, key=cost), fixed),
        ("optimal_max", min(largest, key=cost), largest),
    ]


def replay(cars, route):
    origin = cars[cars.fips == route.origin_fips].reset_index(drop=True)
    destination = cars[cars.fips == route.destination_fips].reset_index(drop=True)
    if (len(origin), len(destination)) != (route.origin_listings, route.destination_listings):
        raise ValueError(f"Check frozen listing counts for {route.towns}")
    edges = eligible_pairs(origin, destination)
    selections = matchings(edges)

    def discount(group):
        ratios = [log(destination.price.iloc[e.index_b] / origin.price.iloc[e.index_a])
                  for e in group]
        return 100 * (1 - exp(median(ratios)))

    greedy = selections[0][1]
    if (len(greedy) != route.near_pair_count
            or round(discount(greedy), 1) != route.near_pair_median_discount_pct):
        raise ValueError(f"Published greedy comparison differs for {route.towns}")

    for method, group, alternatives in selections:
        deletions = [discount(g) for g in combinations(group, len(group) - 1)]
        discounts = [discount(g) for g in alternatives]
        yield dict(
            route=route.towns, method=method, pairs=len(group),
            discount_pct=round(discount(group), 4),
            one_year_gaps=int(sum(e.dy for e in group)),
            median_mileage_gap=median(e.dm for e in group),
            max_mileage_gap=int(max(e.dm for e in group)),
            pairs_in_common_with_greedy=len(set(group) & set(greedy)),
            feasible_matchings=len(alternatives),
            min_pairing_discount_pct=round(min(discounts), 4),
            max_pairing_discount_pct=round(max(discounts), 4),
            leave_one_out_min_pct=round(min(deletions), 4),
            leave_one_out_max_pct=round(max(deletions), 4),
        )


if __name__ == "__main__":
    cars = pd.read_pickle(ROOT / "cache/residuals.pkl")
    routes = pd.read_csv(ROOT / "featured-routes.csv", dtype={"origin_fips": str, "destination_fips": str})
    rows = [row for route in routes.itertuples() for row in replay(cars, route)]
    pd.DataFrame(rows).to_csv(ROOT / "route-sensitivity.csv", index=False)
