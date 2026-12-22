# Decision Memo: one-page checkout test

**To:** Dana (Product), Marcus (Growth), Leo (Finance), Priya (Engineering)
**Test:** Oct 27 - Nov 9, 2026, 35,558 real checkout starters (after removing bots)

> The company is fictional and the data is simulated, but every problem in it is one you will meet on the job.

## Recommendation
**Do not ship the one-page checkout before Black Friday.** Keep the current
checkout through the holidays, fix three things, and re-test in January.

## Why
1. **The headline number is misleading.** All users together show completion
   46.6% -> 49.6% (+3.1 pts). But the
   new page had far more desktop users (53% vs
   33%) because mobile was ramped slowly, and desktop
   users always convert more. Weighting each device fairly, the effect is
   +0.03 pts (95% CI -1.1 pts to +1.1 pts): about zero.
2. **Desktop: more orders, smaller orders.** Completion +2.2 pts
   (CI +0.6 pts to +3.9 pts), about
   23 more orders a day. But the add-on step is gone
   (add-on attach 18.9% -> 3.2%), so
   orders are 5.1% smaller. Revenue per checkout starter:
   -$0.97 (CI -$4.47 to $2.76).
   We can't rule out losing up to ~$4,582 a day. **Revenue guardrail: failed.**
3. **Mobile: worse.** Completion -1.5 pts (CI -2.9 pts to
   -0.02 pts) and revenue per starter -$4.65
   (CI -$7.28 to -$2.10), roughly
   $7,044 a day lost. **Revenue guardrail: failed.** (Mobile had fewer
   treatment users, so its completion result is less certain.)
4. **No bot protection.** Without the CAPTCHA, 771 card-testing bot sessions got
   into the new checkout in 9 days. Shipping this before Black Friday invites fraud.

## Option we considered: ship desktop only
+23 orders a day, but the revenue risk is real and Black Friday is the
worst week to take it. Rejected.

## Next test (January)
* One-page checkout v2: add-on offered inline, bot protection back, sticky pay button on mobile.
* 50/50 on both devices (a short safety ramp is fine, but analyse only the 50/50 days).
* Size it for revenue per starter, not only completion (~55,989 users per group for a 3% change).

## How we know we can trust this
* Plan written before launch: metrics, duration, revenue cap ($735 per user), segments.
* Daily split check (SRM) caught the bots on 2026-11-05.
* Bot rule checked on 30 days of history: it would remove only 0.01% of real users.
* No early stopping. (In an A/A simulation, checking every day "finds" a fake winner 21% of the time.)

## Post-mortem: what we'd do differently
* Ramp both devices the same way, or analyse ramp days separately from day 1.
* Ship bot protection with any checkout change; add a payment-failure alert.
* Consider a sequential test so stakeholders can look early without breaking the stats.
