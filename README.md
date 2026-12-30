# Zen

[![tests](https://github.com/mnshah3/zen/actions/workflows/tests.yml/badge.svg)](https://github.com/mnshah3/zen/actions/workflows/tests.yml)

Zen is the research system I built for my own Indian equity investing. It holds a point-in-time archive of prices, results and company filings, and I use it for two things. It writes me a market brief every weekday morning, and it lets me test stock-picking rules without hindsight.

I come at this as a fundamental investor. I designed the investment process, the data requirements, the rules and the validation, and used AI coding tools to build it. My work was deciding what to test, what was actually known on each date and how to challenge the results. I wasn't trying to demonstrate software engineering.

**[Live dashboard](https://zen-research.pages.dev)** · **[A real morning brief](https://htmlpreview.github.io/?https://github.com/mnshah3/zen/blob/main/docs/sample-brief.html)** · **[The full write-up](docs/in-detail.md)**

## The question

If I screen Indian stocks on fundamentals and market factors, do I actually add anything beyond the market, and beyond simply owning everything that passes the same filters?

Most retail backtests can't answer that honestly because they only test the companies that are still listed today. So the first job was building an archive that doesn't cheat.

## What I found

<!-- numbers:headline:start -->
Over 7.6 years from Feb 2019, the ten stocks my rules ranked highest made
**30.7% a year in a backtest, against 14.4% for the Nifty 500 with
dividends**. On the last 3.6 years, which I held back until the rules were
fixed, they made 34.3% a year against 13.5%. They also beat 96% of 500 random
portfolios picked from the same list of stocks.
<!-- numbers:headline:end -->

<!-- numbers:summary:start -->
| | Whole 7.6 years, a year | Held-back 3.6 years, a year | Worst fall |
|---|---|---|---|
| **My rules** | **30.7%** | **34.3%** | **-33.6%** |
| Every stock that passed the filters, in equal amounts | 22.0% | 21.0% | -47.9% |
| Nifty 500 with dividends | 14.4% | 13.5% | -38.1% |
<!-- numbers:summary:end -->

<!-- numbers:caveat:start -->
I don't read that as proof of skill. Most of the return comes from the market
and from two well-known factors, value and momentum. What's left after them is
5.7% a year, and it isn't statistically significant. The first valid run on
the held-back years gave 29.4% a year. I then fixed two faults in the data,
changed no rule that picks stocks and ran it again. Both runs are on record.
<!-- numbers:caveat:end -->

None of this is money I made. The real test is the paper portfolio, which started on 5 October 2026. Its decisions are recorded before the market opens, and the [dashboard](https://zen-research.pages.dev) shows it whether it's ahead or behind.

[The full result](docs/in-detail.md#the-result) has every benchmark, the checks and what the numbers don't show.

## What didn't work

I keep these because they're the reason the result above is worth anything.

- **Adding my own hard filters.** Version 2 added my limits on ROCE, debt and P/E. It was a smoother ride but it made 21.3% a year against 30.7%, so I kept version 1. [The verdict](data/backtest/v2_verdict.md)
- **Going purely fundamental.** Version 3 used no price trend at all. It passed one of the five tests I'd set before running it. [The verdict](data/backtest/v3_verdict.md)
- **Hunting for multibaggers.** Low-margin small caps looked like they tripled twice as often. My base rate was wrong, and those stocks halve more often too. [The write-up](research/studies/multibagger.md)
- **My first 30% a year.** An early version of this work reported it, and it was a one-day look-ahead bug. That's why I built the test for look-ahead before I built the next strategy.

## How I keep it honest

- **Delisted companies count.** The list of companies on any past date is whatever traded that day, including the ones that have since delisted.
- **Rules first.** Each strategy is written down and published here before it's tested.
- **No peeking.** I run a strategy on the full archive and again on an archive cut off at that date. Both answers have to be identical.
- **Two builds.** A second engine, written from the rules alone, has to agree on every holding and every daily value.
- **Mistakes stay public.** I keep [a list of what I got wrong](docs/in-detail.md#mistakes) and how I found it, and [a log of every formal test](state/trials.jsonl), failures included.

## The morning brief

The brief reads the market before it reads the news. It starts with breadth, unusual volume and 52-week highs and lows, then goes looking for the filings and stories that explain what happened. Stories are also ranked against the themes I follow, such as data centres, nuclear, water and defence.

## The data

<!-- numbers:archive:start -->
```
prices        5,549,034 rows · 2,959 sessions · 4,203 ticker symbols · Jan 2015 to Dec 2026
filings         834,820 announcements · 2,653 symbols · Jan 2022 to Dec 2026
fundamentals    111,519 quarterly results filings · 2,726 symbols · quarters ending Mar 2018 to Sep 2026
indices              28 NSE index series · Jan 2015 to Dec 2026
```

Counted up to 29 Dec 2026.
<!-- numbers:archive:end -->

Most of it comes from NSE's own files, and it updates itself every weekday on GitHub Actions.

## Where to look

| If you want | Go to |
|---|---|
| The live paper record | [zen-research.pages.dev](https://zen-research.pages.dev) |
| The full result and its limits | [docs/in-detail.md](docs/in-detail.md#the-result) |
| The rules, fixed before the test | [research/strategy/v1-spec.md](research/strategy/v1-spec.md) |
| Each headline figure with its source file | [baseline_report.md](data/backtest/v1_final/baseline_report.md) |
| The look-ahead test | [zen/validation/leak.py](zen/validation/leak.py) |
| How to run it | [docs/in-detail.md](docs/in-detail.md#running-it) |

## What it can't do yet

Tagged balance sheets only start in September 2022, so I can screen on debt and return on capital today but can't backtest them properly before then. The paper record is also still short. More of it, on data that doesn't exist yet, is the only evidence that will settle the question.

Zen places no orders. It produces evidence, and I make the decisions.
