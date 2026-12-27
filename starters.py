"""
The moods, the well-known movies that a new visitor can pick from, and the demo profiles.

A mood is only a set of genres. The website sends its key with each request, and it is
never saved with the guest's data.
"""

import re

# key: (name, title of its row, a movie needs one of these genres, and none of these)
MOODS = {
    "funny": ("Something funny", "Something funny for you", ["Comedy"], ["Crime", "Horror", "Thriller", "War"]),
    "exciting": ("Exciting", "Something exciting for you", ["Action", "Adventure"], ["Children"]),
    "dark": ("Dark and tense", "Something dark and tense for you", ["Crime", "Horror", "Mystery", "Thriller"], ["Children", "Comedy"]),
    "romantic": ("Romantic", "Something romantic for you", ["Romance"], ["Horror", "War"]),
    # Not "Animation", because that includes films like South Park
    "family": ("Family time", "For family time", ["Children"], ["Horror"]),
    "moving": ("Moving stories", "Moving stories for you", ["Drama"], ["Action", "Comedy", "Horror", "Sci-Fi", "Thriller"]),
}
# Four users of ml-latest-small, each with more than 100 ratings and a different taste.
# key: (name, MovieLens user, some of the movies that they rated 4 stars or higher)
PROFILES = {
    "family": ("Family movies", 306, [60069, 177765, 134853, 68954, 6377, 152081, 115664, 136016]),
    "crime": ("Crime", 405, [288, 32587, 296, 1213, 1206, 111, 55820, 1089]),
    "scifi": ("Sci-fi", 184, [109487, 164179, 79132, 112852, 89745, 106920, 122912, 48780]),
    "romance": ("Romance", 563, [1035, 6732, 899, 134393, 597, 912, 595, 4447]),
}
KNOWN = 50  # a movie with this many ratings counts as well known
STARTERS = 24
# Most well-known movies are from the 1990s and 2000s, so each period gets its turn
PERIODS = [(0, 1969), (1970, 1979), (1980, 1989), (1990, 1999), (2000, 2009), (2010, 9999)]


def fits(mood, genres):
    _, _, wanted, unwanted = MOODS[mood]
    return bool(set(wanted) & set(genres)) and not set(unwanted) & set(genres)


def series(title):
    """The same for 'Star Wars: Episode IV' and 'Star Wars: Episode V', or 'Toy Story 2'."""
    title = re.sub(r"^(the|a|an) ", "", title.lower())
    return re.split(r":| and the | part | \d+$| [iv]+$", title)[0].strip()


def choose(movies, count, used):
    """
    Take a movie from each period in turn. Among the 6 most rated movies that are left in
    it, prefer genres that were not chosen often. `movies` has the most rated first.
    """
    periods = [[m for m in movies if low <= (m["year"] or 0) <= high] for low, high in PERIODS]
    chosen, genres = [], {}
    while len(chosen) < count and any(periods):
        for period in periods:
            period[:] = [m for m in period if series(m["title"]) not in used]
            if not period or len(chosen) == count:
                continue
            best = min(
                period[:6],
                key=lambda m: sum(genres.get(g, 0) for g in m["genres"]) / len(m["genres"]),
            )
            chosen.append(best)
            used.add(series(best["title"]))
            for genre in best["genres"]:
                genres[genre] = genres.get(genre, 0) + 1
    return chosen


def starters(movies, mood=None):
    """Half fit the mood and half are varied. Without a mood, all are varied."""
    used = set()
    fitting = [m for m in movies if mood and fits(mood, m["genres"])]
    matching = choose(fitting, STARTERS // 2, used) if mood else []
    others = [m for m in movies if not (mood and fits(mood, m["genres"]))]
    return {"matching": matching, "varied": choose(others, STARTERS - len(matching), used)}
