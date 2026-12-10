"""The studies behind Tempus's techniques, so you can read them yourself.

Each entry: authors, year, title, venue, a DOI link, and the finding in one line (what the study found,
in plain words; never more than the paper says). Cards in the playbook and the money coach point here by key.
"""
from __future__ import annotations

REFS: dict[str, dict] = {
    "gollwitzer2006": {
        "authors": "Gollwitzer, P. M. & Sheeran, P.", "year": 2006,
        "title": "Implementation intentions and goal achievement: A meta-analysis of effects and processes",
        "venue": "Advances in Experimental Social Psychology, 38, 69–119", "url": "https://doi.org/10.1016/S0065-2601(06)38002-1",
        "finding": "Across 94 studies, deciding in advance when, where and how you'll act (if-then plans) had a medium-to-large "
                   "effect on reaching goals (d ≈ 0.65)."},
    "milkman2014": {
        "authors": "Milkman, K. L., Minson, J. A. & Volpp, K. G. M.", "year": 2014,
        "title": "Holding the Hunger Games hostage at the gym: An evaluation of temptation bundling",
        "venue": "Management Science, 60(2), 283–299", "url": "https://doi.org/10.1287/mnsc.2013.1784",
        "finding": "Letting people enjoy tempting audiobooks only at the gym increased their gym visits."},
    "dai2014": {
        "authors": "Dai, H., Milkman, K. L. & Riis, J.", "year": 2014,
        "title": "The fresh start effect: Temporal landmarks motivate aspirational behavior",
        "venue": "Management Science, 60(10), 2563–2582", "url": "https://doi.org/10.1287/mnsc.2014.1901",
        "finding": "People pursue goals more after 'new beginnings' such as the start of a week, a month or a birthday."},
    "cuijpers2007": {
        "authors": "Cuijpers, P., van Straten, A. & Warmerdam, L.", "year": 2007,
        "title": "Behavioral activation treatments of depression: A meta-analysis",
        "venue": "Clinical Psychology Review, 27(3), 318–326", "url": "https://doi.org/10.1016/j.cpr.2006.11.001",
        "finding": "Scheduling small rewarding activities (behavioural activation) clearly improved mood, comparable to "
                   "cognitive therapy."},
    "holtlunstad2010": {
        "authors": "Holt-Lunstad, J., Smith, T. B. & Layton, J. B.", "year": 2010,
        "title": "Social relationships and mortality risk: A meta-analytic review",
        "venue": "PLoS Medicine, 7(7), e1000316", "url": "https://doi.org/10.1371/journal.pmed.1000316",
        "finding": "Across 148 studies, people with stronger social relationships had about 50% higher odds of survival."},
    "berman2008": {
        "authors": "Berman, M. G., Jonides, J. & Kaplan, S.", "year": 2008,
        "title": "The cognitive benefits of interacting with nature",
        "venue": "Psychological Science, 19(12), 1207–1212", "url": "https://doi.org/10.1111/j.1467-9280.2008.02225.x",
        "finding": "A walk in a park improved directed attention more than a walk in a city street."},
    "albulescu2022": {
        "authors": "Albulescu, P. et al.", "year": 2022,
        "title": "“Give me a break!” A systematic review and meta-analysis on the efficacy of micro-breaks for increasing "
                 "well-being and performance",
        "venue": "PLoS ONE, 17(8), e0272460", "url": "https://doi.org/10.1371/journal.pone.0272460",
        "finding": "Short breaks (10 minutes or less) raised vigour and reduced fatigue."},
    "masicampo2011": {
        "authors": "Masicampo, E. J. & Baumeister, R. F.", "year": 2011,
        "title": "Consider it done! Plan making can eliminate the cognitive effects of unfulfilled goals",
        "venue": "Journal of Personality and Social Psychology, 101(4), 667–683", "url": "https://doi.org/10.1037/a0024192",
        "finding": "Making a specific plan for an unfinished goal stopped it from intruding on people's thoughts."},
    "steel2007": {
        "authors": "Steel, P.", "year": 2007,
        "title": "The nature of procrastination: A meta-analytic and theoretical review of quintessential self-regulatory failure",
        "venue": "Psychological Bulletin, 133(1), 65–94", "url": "https://doi.org/10.1037/0033-2909.133.1.65",
        "finding": "Procrastination is strongly linked to how aversive a task feels; making the start smaller and clearer "
                   "targets exactly that."},
    "lally2010": {
        "authors": "Lally, P., van Jaarsveld, C. H. M., Potts, H. W. W. & Wardle, J.", "year": 2010,
        "title": "How are habits formed: Modelling habit formation in the real world",
        "venue": "European Journal of Social Psychology, 40(6), 998–1009", "url": "https://doi.org/10.1002/ejsp.674",
        "finding": "A daily behaviour took a median of 66 days to become automatic, and missing one day didn't undo progress."},
    "thaler1981": {
        "authors": "Thaler, R. H. & Shefrin, H. M.", "year": 1981,
        "title": "An economic theory of self-control",
        "venue": "Journal of Political Economy, 89(2), 392–406", "url": "https://doi.org/10.1086/260971",
        "finding": "People use simple rules (like waiting before buying) to restrain the impulsive part of themselves."},
    "frederick2009": {
        "authors": "Frederick, S., Novemsky, N., Wang, J., Dhar, R. & Nowlis, S.", "year": 2009,
        "title": "Opportunity cost neglect",
        "venue": "Journal of Consumer Research, 36(4), 553–561", "url": "https://doi.org/10.1086/599764",
        "finding": "Simply reminding people what else the money could buy made them less likely to buy."},
    "russo2018": {
        "authors": "Russo, D. J., Van Roy, B., Kazerouni, A., Osband, I. & Wen, Z.", "year": 2018,
        "title": "A tutorial on Thompson sampling",
        "venue": "Foundations and Trends in Machine Learning, 11(1), 1–96", "url": "https://doi.org/10.1561/2200000070",
        "finding": "How Tempus picks: try options in proportion to the chance each is the best, given results so far."},
}


def cite(key: str) -> dict:
    return {**REFS[key], "key": key}
