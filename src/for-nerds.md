---
title: For Nerds
style: about.css
toc: true
---

# For Nerds

<div></div><!-- keeps the first section a heading in the table of contents (Framework treats an h2 right after the h1 as a subtitle) -->

## Expected goals (PWHL)

The PWHL expected goals model is a gradient boosting logistic using xgboost. The model was fit with five-fold cross-validation, grouped by game. As the PWHL has no Fenwick data, the model is trained only on shots on goal. Empty net goals are assigned values of 1.0, and penalty shots are assigned values of 0.33.

Coordinates are normalized to one quadrant. No venue adjustment is attempted.

| Feature | Importance | Notes |
| --- | --- | --- |
| Distance | 25.6% | Feet from the net |
| Lateral distance | 22.3% |  |
| Angular speed from previous event | 7.6% |  |
| Rebound | 7.6% | Within 3 s of a same-team shot |
| Distance from goal line | 6.7% |  |
| Skaters against | 4.7% |  |
| Angle | 4.4% | Degrees |
| Shot type | 3.5% | Wrist, snap, slap, backhand, tip, default |
| Speed from previous event | 3.4% |  |
| Time remaining | 2.8% |  |
| Time since previous event | 2.7% |  |
| Distance from previous event | 2.5% |  |
| Royal road | 1.7% | Whether the puck crossed the center of the ice since the previous event; minimum angle change 20 degrees |
| Previous event | 1.4% | Faceoff, hit, penalty, goalie change, shot, blocked shot, penalty shot, none |
| Period | 0.9% |  |
| Off hand | 0.6% | Shot from the side opposite the shooter's handedness |
| Score differential | 0.5% |  |
| Skaters for | 0.4% |  |
| Glove side | 0.2% | Shot from the goalie's glove side of the ice |
| Own goalie pulled | 0.2% |  |
| Previous event by same team | 0.1% |  |
| Behind the net | 0.0% |  |

To address between-season variance in goal scoring, all expected goals values are given a log odds offset to adjust the total xG towards the total G for each season. The offset is scaled by xG / (xG + 100), the equivalent of observing 100 goals on 100 xG prior to the season starting.

The model achieves an AUC of 0.729.

## Expected goals (NCAA)

The NCAA expected goals model is a gradient boosting logistic using xgboost. The model was fit using five-fold cross-validation, grouped by game. Two models are trained: the first predicts whether a shot attempt is on target given that it is not blocked, the second predicts whether a shot on target is a goal. For team and skater analysis, these are multiplied to form Fenwick-based expected goals. For goaltender analysis, only the second stage is used.

Coordinates are venue-adjusted, as detailed below.

As with the PWHL model, penalty shots are fixed at 0.33, and the stage 2 model assigns empty net shots a value of 1.

| Feature | Stage 1 importance | Stage 2 importance | Notes |
| --- | --- | --- | --- |
| Distance | 36.8% | 37.9% |  |
| Time since previous event | 12.9% | 9.8% |  |
| Distance from goal line | 17.2% | 3.8% | Venue-adjusted |
| Lateral distance | 3.3% | 12.6% | Venue-adjusted |
| Angular speed from previous event | 5.5% | 6.1% |  |
| Speed from previous event | 5.4% | 5.4% |  |
| Distance from previous event | 5.4% | 3.9% |  |
| Angle | 3.4% | 5.2% | Degrees from goal line center |
| Time remaining | 3.3% | 3.7% |  |
| Strength | 0.4% | 3.4% | EV, PP, SH |
| Shot on empty net | 3.4% | — |  |
| Score differential | 0.4% | 2.6% |  |
| Previous event | 1.3% | 1.7% | Faceoff, penalty, goalie change, shot on goal, shot off target, shot off the post, blocked shot, goal, none |
| Previous event by same team | 0.7% | 2.1% |  |
| Period | 0.3% | 0.7% |  |
| Rebound | 0.2% | 0.4% | Within 3 s of a same-team shot on goal |
| Royal road | 0.0% | 0.4% | Rebounds only |
| Own goalie pulled | 0.0% | 0.1% |  |
| Behind the net | 0.0% | 0.0% |  |

Stage 1 achieves 0.613 AUC. Stage 2 achieves 0.732 AUC. The combined model achieves 0.755 AUC.

## NCAA venue adjustment

Games where coordinates were not recorded or with significant proportions of improperly recorded shots (cough cough Franklin Pierce cough cough Post) were excluded from all models.

For each venue, unblocked shot attempts recorded elsewhere between teams that played at the venue were collected as a reference set. The reference set was adjusted with iterative proportional fitting so that the proportions of shots for and against each team in the reference set matched the venue.

Venue adjustment for each of X and Y coordinates was then done by percentile mapping, where the *p*-th percentile shot from a venue was mapped to the *p*-th percentile reference shot.

## RAPM

Regularized adjusted plus-minus, the main feeder model for net impact, is a ridge regression that predicts the rate of expected goals generation for each 'stint' of a game, defined as a time between any player changes or stoppages. Features are one-hot encoded player indicators for both attacking and defending, as well as context terms: which team is at home, the score state (leading by 2+, 1, 0, trailing by 1, 2+), and whether the stint began with a faceoff and where that faceoff was. The 5v5 model also includes whether each team played the day prior and whether the stint began due to a penalty expiring and for whom.

Two RAPM models are trained for each season, one for 5v5 play and another for special teams. The ridge penalty coefficient, one for each model, is chosen by cross-validation, grouped by game.

Rather than shrink towards zero, the target of the ridge penalty is the trend from the previous season, following the methodology of Patrick Bacon at [HockeyStats](https://hockeystats.com/methodology/rapm). Due to the high quality of PWHL rookies, they are shrunk towards average.

There are significant errors in the shift data. Four games are excluded for low quality:

- 1/10/2024 - Montreal at New York
- 4/28/2024 - Toronto at New York
- 12/18/2024 - Toronto at New York
- 2/11/2025 - Minnesota at Toronto

The following errors are present:
- 14% of team-seconds have a different number of skaters than expected by the events feed, of which 91% have too few.
- 1800 shifts do not have recorded end times, of which 400 have start times only. These were imputed by ending them at the next timestamp where a team would have too many skaters, with a 60s cap. The remaining 1400 were not imputed.

Simulations were run both before and after fitting to compare model quality with and without the data errors. Both simulations concluded that the model did not lose significant predictive power.

## Shooting and goaltending talent

Shooter and goaltending talent are estimated with a logistic regression. One hot encoded shooters and goaltenders are regressed along with the shot's xG value to determine the effect of the player and the goaltender. A ridge penalty is applied separately to the shooters and the goaltenders, tuned across seasons. Priors are done in the same manner as for RAPM.

## Net Impact

Net impact is a goals above average per 60 metric. 

5v5 and special teams RAPM are scaled by the average proportion of the game at those strengths. 

A player's shooting log-odds offset is applied to all shots taken by players at that position to get the per-shot impact of the player's shooting talent. It is then scaled by the average number of shots a player at that position takes per 60.

Penalty taking impact is estimated as the average net xG cost of a minute of penalties, approximately 0.08 xG, plus 0.33 for penalty shots. Each player's rate of xG loss from penalties was calculated, then shrunk with empirical-Bayes Poisson-gamma shrinkage to avoid overfitting. Rookies are shrunk towards their position average; returning players are shrunk towards their previous shrunk rate, scaled by the year over year difference in penalty rates.

The final net rating is 5 times the z-score centered on the average 'regular', defined as the (18 x total teams) players with the most ice time. For 2025–26, this was the top 144 players.

## Data Source

PWHL data is from the league's HockeyTech feed, updated daily. 

NCAA data is from the Genius Sports stats feed via the USCHO game pages, updated weekly.
