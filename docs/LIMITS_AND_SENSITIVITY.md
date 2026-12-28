# Limits and sensitivity

The balance depends on which blocks match the mining pattern and which of their original rewards remained unspent at the census date. I can sum those outputs to the satoshi. Identifying who controlled the keys requires evidence beyond that calculation.

## Changing the threshold

| Selection | Mined | Spent | Unspent | Original unspent BTC |
|---|---:|---:|---:|---:|
| HIGH only | 22,122 | 26 | 22,096 | 1,104,802.49 |
| HIGH and MED | 22,368 | 34 | 22,334 | 1,116,702.49 |
| Include all 61 borderline | 22,429 | 43 | 22,386 | 1,119,302.49 |

The **1,104,802.49 to 1,119,302.49 BTC** range shows what happens when I change the cutoff on the same data. Dropping MED removes 238 unspent rewards, while including BORDERLINE adds 52 to the main estimate. Every selection includes all four fee-bearing rewards and excludes Genesis. The endpoints carry no statistical coverage guarantee.

## The 52 unanimous unspent exclusions

The [disputed list](../data/disputed_exclusions_52.csv) contains 52 unspent rewards on Ben Sigman's list that the replay excluded outright. Each is worth 50 BTC. Restoring all 52 would add **2,600 BTC**. Including the unspent BORDERLINE rewards above happens to add the same amount from a different set of blocks.

Overlapping counters from January 23 to 26, 2009 account for 40 of the 52 exclusions (#1,410 through #1,921). The restart at #79 through #81 accounts for #80 and #81. Other examples include the end of a run at #11,003 and #11,004 and competing counters at #19,114 and #19,115. The ordering dispute at #2,173 through #2,177 appears separately in the [full comparison](../data/bensig_reconciliation_diff.csv) and contributes nothing to the 2,600 BTC figure.

## How the rules can fail

- **Coincidental matches.** Blocks 2,577 and 24,372 fit the local counter well, yet their first spends included 160 and 718 other rewards from outside all five lanes, respectively. Even a strong anchor can belong to another miner, and an unspent reward offers no comparable way to spot the error.
- **Missed sequences.** The ordering check can favor an earlier high counter over a genuine restart. At height 2,172 the counter reads 11, then drops to 4 and climbs through 7, 8 and 9 at 2,173 through 2,175 and 2,177 before returning to 11 at 2,179. How the classifier handles that first drop can change several nearby classifications together.
- **Low values of byte 79.** The classifier allows values below 16. They account for 1,374 blocks in the main set and 56 of the 61 borderline blocks. When I masked one in twelve accepted anchors at a time and refitted the runs, errors clustered at the edges. Testing known anchors this way cannot reveal entire runs the classifier missed.
- **Spring additions.** Of the 350 additions after 49,973, 324 are HIGH and 26 MED. Blocks 52,955, 52,967, 53,003, 53,117, 53,161 and 53,882 each score below 0.60. The last block's score depends on how much later data goes into the background frequencies. The [audit table](../data/additions_audit.csv) flags competing counter sequences and abrupt changes of slope.
- **Ordinary mining software.** Satoshi could have mined with stock Bitcoin software and left the same traces as other early miners. The ledger puts no upper bound on those rewards, purchases, gifts or unrelated wallets. Several people could also have shared the distinctive mining setup.

Because the classifier uses only mining data, spending provides a separate check on the selection. A low spend rate fits a common mining pattern, but lost keys or other inactive miners could produce the same result. One wallet can account for many rewards, so treating all 4,343 blocks in the spring comparison as independent trials would overstate precision.

## A separate model for gross mining

A second way to estimate mining activity starts with the blocks outside the active lanes through height 54,316. Their count lets us estimate how many blocks other miners found, including those that happened to land inside the lanes. This calculation ignores individual classifier scores and estimates **gross subsidies before spending**, excluding fees.

For each fixed period, let N be its length, K the unknown number of pattern blocks and O the observed number outside the active lanes. Assume every pattern block falls inside those lanes and each remaining block independently lands inside with probability p equal to the number of active lanes multiplied by 2,500 / 65,536. Under those assumptions, the outside count and the estimate follow these equations.

```text
O follows Binomial(N - K, 1 - p)
estimated K = N - O / (1 - p)
```

Each period ends at the last observed block in a lane, while the classifier keeps the first two lanes eligible for another 11 and 12 blocks respectively. The model also ignores the temporary S0 counter restriction.

| Heights | Active lanes | Outside O | Estimated K | Component bounds |
|---|---:|---:|---:|---:|
| 1 to 18,004 | 5 | 3,645 | 13,499.9 | 13,417 to 13,580 |
| 18,005 to 21,296 | 4 | 981 | 2,134.4 | 2,097 to 2,169 |
| 21,297 to 25,735 | 3 | 1,878 | 2,318.3 | 2,276 to 2,359 |
| 25,736 to 54,316 | 2 | 22,156 | 4,595.0 | 4,483 to 4,705 |
| **Total** | | **28,660** | **22,547.6** | **22,273 to 22,813** |

For each period, invert both binomial tails at 0.05 / 8 for integer values of N minus K, convert the bounds back to K and sum the endpoints across periods. The Bonferroni adjustment gives at least 95% nominal simultaneous coverage **conditional on the model and fixed periods**. Multiplying the endpoints by 50 gives **1,113,650 to 1,140,650 BTC**. The verifier reproduces the component bounds in `results.gross_model`.

Lowering the probability that another miner lands inside the lanes by one percentage point raises the estimate to 22,897 blocks. Raising it by one point lowers the estimate to 22,191, putting both alternatives outside the interval. Shared software, correlated wallets, nonuniform guesses and periods chosen after seeing the chain all weaken the coverage interpretation. The interval gives no probability that Satoshi owned any particular reward.

## Checking the late mining share

At heights #40,000 through #44,999 the classifier selects 624 HIGH and 48 MED blocks, or **672 of 5,000 (13.44%)**. Older classifiers that followed fixed counter steps put the share below 2% in this window.

An independent check uses aggregate nonce frequencies without fitting counter runs. Of the 5,000 blocks, 3,967 fall outside S0 and S2. Applying the model above gives `1 - (3967 / 5000) / (1 - 5000 / 65536)`, or **14.1%**. The two estimates agree on the scale of mining activity. They share the same lane boundaries and cannot establish which individual rewards belonged to Satoshi.

## Timing and evidence

**December 19, 2026.** The census covers all 22,429 non-Genesis candidates. In the [summary](../data/satoshi_summary_exact.json), each `evidence.amounts` row lists height, final balance in satoshis, total received in satoshis and transaction count. Each character in `evidence.atlas` records the spend flag for one block, starting at height 1. The verifier reconciles both records with the 43 candidate first spends, including nine borderline rewards, and checks early spends against SQLite wherever possible.

**December 27, 2026.** I sampled four unspent HIGH blocks per lane by height, taking the first, one-third, two-thirds and last positions. Targeted checks also covered the three final change outputs and both July outputs. A separate sample of 83 outputs included 30 HIGH and 53 comparison blocks classified as `EXTERNAL_COLLISION`. All remained unspent on BTC, BCH and BSV in the stored checks, which cover only the sampled fork outputs.

Of the 59 records in `evidence.live`, 58 succeeded and one hit a rate limit. A retry supplied the missing batch, and `evidence.spot_checks` holds seven separate targeted observations. The JSON uses the December 27 quote of $49,896 per BTC, and the README uses December 29 prices. The BTC totals stay the same at any price.

**Retrospective replay.** I tested the four December 2026 exclusions after the transfers became public. The classifier receives no spend fields, tracker identities or public-list labels, but I tuned the rules and chose the endpoint with the historical record available. The result cannot establish what anyone would have predicted before December.

**Last observed activity.** Extending the fitted cutoff from 54,316 through 55,000 added no matches in the sensitivity test. A separate exploratory scan through 100,000 found no comparably sustained return of the spring pattern. The bundled replay ends at 55,000 and omits both the longer scan and the masking experiment. A brief restart, different software or a new set of lanes could escape detection. The last observed matches tell us little about hardware count, intent or retirement.

## What a pass means

The [verifier](../verify.py) checks the chain commitments, original reward amounts, classification, ledger, comparisons and consistency of the dated records. SHA-256 detects a changed file relative to the supplied fingerprints. It cannot authenticate the publisher, prove an explorer's completeness or certify the historical names in the [spend audit](SPEND_AUDIT.md). A current balance requires a new outpoint census against later chain data.
