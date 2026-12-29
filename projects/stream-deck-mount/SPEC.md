# stream-deck-mount — design spec

Ported from a Claude 3D Builds design. All units millimetres. The first strut was
printed from that design's own mesh; a boolean diff against it leaves about 0.05% of
the volume on either side, in skins a few hundredths thick. Only the cable groove has
changed since, and **that version has not been printed**.

## Interfaces

| Feature | Value | Source |
|---|---|---|
| Deck outline | 84 × 118 | published |
| Deck thickness | 19.3 logo edge, 13.5 opposite | measured to about 1, confirmed by the fit test |
| Deck's case, feet and cable exit | see `deck()` | read off photos |
| Cable | ⌀3 | measured, "about" |
| T-slot | 13 deep or more | measured |
| Handbrake and wheel positions | not in the model | read off two photos, to about 5 |

## Design choices

| Choice | Why |
|---|---|
| Reaches forward instead of standing level with the upright | The hand on the handbrake needs the room below. |
| Prints standing | Every layer then holds the lips, the spring leaf and its slit, with no supports. |
| Only a ridge at x = 0 touches the deck's back | A key press goes into the ridge and the solid lip, never into the spring. |
| Bolts in the middle of the strut's root | With the root beside the bolts, a sideways knock bent the plate in the strength test. |
| 3.6 under the washers | The walls from both sides meet there and it prints solid. Thicker is hollow, and tightening would crush it. |
| Finger behind the deck | Stops the spring lip after about 5, and its thick foot holds the floor in a knock from above. |
| Groove wider than the cable, with three short clips | The first one was narrower than the cable all along, and the cable didn't quite fit. Plastic this thick doesn't give. |
| Groove opens on a slope up the strut's side | The cable bends in there from straight down, and would otherwise go round a sharp edge. |
| Roof of the lower key way overhangs | It is inside the hole the key goes through, and it printed well enough to use. |

## Load estimate

FEA on the source design with 4 walls at 0.45, PLA, for a strut bolted to a rigid
upright. The target was a safety factor of 2 at 50 N.

| 50 N | Safety factor |
|---|---|
| Hard press on a key | 3.5 |
| Knock from the front | 2.8 |
| Knock from the side | 3.4 |
| Knock from above | 3.0 |

With 3 plain walls the lowest is 2.25, from the front. With the first, smaller groove
it was 2.5. The real print has 3 walls with wider inner
lines, which the solver could not model. Leaning, creep and real impacts are not
covered.
