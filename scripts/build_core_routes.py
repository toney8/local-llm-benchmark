"""Fetch the first reference table: all pairs of home + six destinations, plus the legs the original article lists."""
from itertools import permutations

from benchmark import places
from benchmark.routes import RouteTable

ARTICLE = """tucson>los_angeles petrified_forest>chiricahua grand_canyon>los_angeles tucson>barstow chiricahua>barstow
tucson>palm_springs holbrook>barstow anza_borrego>tucson chiricahua>sedona anza_borrego>phoenix los_angeles>twentynine_palms
joshua_tree>lake_havasu lake_havasu>sedona grand_canyon>williams williams>holbrook holbrook>petrified_forest
petrified_forest>safford safford>chiricahua chiricahua>willcox willcox>tucson tucson>yuma yuma>anza_borrego anza_borrego>julian
julian>los_angeles twentynine_palms>kingman kingman>grand_canyon petrified_forest>show_low show_low>safford safford>willcox
willcox>chiricahua chiricahua>tucson anza_borrego>palm_springs palm_springs>los_angeles show_low>willcox
joshua_tree>twentynine_palms twentynine_palms>joshua_tree joshua_tree>kingman yuma>palm_springs""".split()
REFERENCE_TRIP = [
    ["los_angeles", "twentynine_palms"], ["twentynine_palms", "kingman"], ["kingman", "grand_canyon"],
    ["grand_canyon", "sedona"], ["sedona", "petrified_forest", "show_low"], ["show_low", "willcox"],
    ["willcox", "chiricahua", "tucson"], ["tucson", "yuma"], ["yuma", "anza_borrego"],
    ["anza_borrego", "palm_springs"], ["palm_springs", "los_angeles"]]


def main() -> None:
    gaz = places.load()
    table = RouteTable(gaz, online=True)
    pairs = [f"{a}>{b}" for a, b in permutations((places.HOME, *gaz.required), 2)]
    for key in dict.fromkeys(pairs + ARTICLE):
        table.minutes(*key.split(">"))
    print(len(table.legs), "legs; missing:", sorted(table.missing))
    for stops in REFERENCE_TRIP:
        minutes = table.path_minutes(stops)
        print(f"{' > '.join(stops):50s} {minutes:6.0f} min", "OVER 5 h" if minutes > 300 else "")


if __name__ == "__main__":
    main()
