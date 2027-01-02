"""What changed in each release, newest first, for the Release history page and the note on the dashboard.

Every pull request that raises `__version__` adds an entry at the top. Write for people using the site: what they'd
notice, in a few words. This page is public, so leave out how the site is built, hosted or run.
"""

from datetime import date
from typing import NamedTuple, Tuple


class Release(NamedTuple):
    version: str
    day: date
    name: str                  # the release's headline feature, also shown on the dashboard
    changes: Tuple[str, ...]

    @property
    def released_on(self) -> str:
        return f"{self.day:%B} {self.day.day}, {self.day.year}"


RELEASES: Tuple[Release, ...] = (
    Release("0.3.15", date(2027, 1, 2), "Workout Sizes", (
        "The Volume page now has a chart of how much you lift per workout, for any milestone or for all your workouts.",
    )),
    Release("0.3.14", date(2027, 1, 2), "Days per Workout", (
        "The milestones table on the Volume page now shows your days per workout for each milestone.",
    )),
    Release("0.3.13", date(2027, 1, 2), "Milestone Celebrations", (
        "When you pass a milestone for total weight lifted, the dashboard now celebrates it.",
        "Milestones come every 500,000 lbs up to 3 million, then every million.",
    )),
    Release("0.3.12", date(2026, 12, 31), "Site Polishing", (
        "Sign out is now in the menu on every page, not just the dashboard.",
        "The dashboard shows how long you'll stay signed in, in hours instead of minutes.",
        "The Strength, Volume and Balance pages now say more clearly that your history is never kept on our server.",
        "The dashboard now shows you where to export your workouts and movements.",
    )),
    Release("0.3.11", date(2026, 12, 31), "Small Fixes", (
        "Last 1RM now skips recovery-mode workouts and movements you skipped, and shows your last real one.",
        "The last number on the Strength benchmark chart is no longer cut off.",
    )),
    Release("0.3.10", date(2026, 12, 31), "A Better Welcome", (
        "The home page now shows what Tonal Planner can do today, including the library, custom builder and your weights "
        "for any workout.",
        "On a phone, there's now a menu and a Sign in button before you sign in.",
        "Links you share now show a preview with a picture.",
        "If a link is wrong or something breaks, you get a proper page with a way back.",
        "The privacy page explains how to have your account record deleted.",
    )),
    Release("0.3.9", date(2026, 12, 31), "Owner's Manual and Send Feedback", (
        "There's now an owner's manual, with pictures, covering every page, filter and chart.",
        "A one-page overview is there to share with other Tonal owners.",
        "You can read both without signing in.",
        "A new feedback form: request a feature, report a bug, or just get in touch.",
        "Find it at the bottom of the dashboard and of every page. You don't need to be signed in.",
        "Add your email if you'd like a reply.",
    )),
    Release("0.3.8", date(2026, 12, 29), "Ready for more people at once", (
        "Server changes to handle more people using the site at the same time.",
        "If Tonal is too busy to sign you in, you're now asked to try again in a minute, instead of being told your "
        "email and password weren't accepted.",
        "When a lot of new people join at once, first-time sign-ins wait in a short line. You'll see how many people are "
        "ahead of you, and you're signed in automatically when it's your turn.",
        "If you've signed in before, you never wait in line.",
    )),
    Release("0.3.7", date(2026, 12, 29), "Projected Volume", (
        "The custom builder shows the total volume to expect from your workout, based on your 1RM and on your last "
        "session, and updates as you make changes.",
        "Plan Workout shows it too, and it's included when you save, copy or print a plan.",
        "The estimate includes the extra volume you get from Chains, Eccentric and Smart Flex.",
        "Lifts done for time are estimated, and marked as approximate.",
    )),
    Release("0.3.6", date(2026, 12, 29), "Weighted Static Movement Support", (
        "Weighted movements done for time, like Suitcase March and Pallof Hold, no longer show a 1RM, 1RM PRs or "
        "volume. Tonal doesn't count their volume, and the 1RM was only the weight you used. Your PR count may drop "
        "a little.",
        "Movements done for time now show your total time, your longest session and a chart of time per session.",
        "The workout page compares them with last time by weight and time.",
        "Each timed set shows how long you really went, not just the time it was set for.",
    )),
    Release("0.3.5", date(2026, 12, 28), "Time Under Tension", (
        "Added time under tension and workout density to the workout display.",
        "The Workouts page shows your total and average time under tension.",
        "The workouts export includes time under tension and density.",
        "Exported files now have your name in the file name.",
    )),
    Release("0.3.4", date(2026, 12, 28), "Release history", (
        "This page: what's new in each version of Tonal Planner, newest first.",
        "The latest release is noted at the bottom of the dashboard.",
    )),
    Release("0.3.3", date(2026, 12, 28), "Initial Aero support", (
        "Tonal 2's Aero movements now show up by name: Aero Pull, Aero Mini Pull, Aero Twist, Aero Chop and Aero Lunge.",
        "Each Aero set shows its resistance level, like \"Level 3\", in a workout's plan and in the image you save.",
        "Search the Library for workouts with Aero movements.",
        "Two older movements that showed as \"Unknown movement\" have their names back: Kneeling Cable Crunch and "
        "Kneeling Oblique Cable Crunch.",
    )),
    Release("0.3.2", date(2026, 12, 28), "Behind-the-scenes upkeep", (
        "Small updates to account records. Nothing looks or works differently.",
    )),
    Release("0.3.1", date(2026, 12, 28), "Only your new workouts load", (
        "After a new workout, only that workout is loaded and added to your saved history, instead of everything again.",
        "A message says when new workouts have loaded, with a button to show them.",
    )),
    Release("0.3.0", date(2026, 12, 28), "Settings and saved history", (
        "Your workout history is saved in your own browser, so it's there right away the next time you sign in.",
        "A new Settings page: change your display name, turn saved history off, delete the saved copy, or reload it "
        "from Tonal.",
        "The Privacy & data page explains what's saved and where.",
    )),
    Release("0.2.0", date(2026, 12, 28), "Behind-the-scenes upkeep", (
        "Groundwork for future features. Nothing looks or works differently.",
    )),
    Release("0.1.2", date(2026, 12, 27), "More reliable PRs", (
        "On one-side-at-a-time movements, a set logged with all its reps on one side no longer counts toward your "
        "Best 1RM or PRs when it runs past 15 reps. An ERR badge marks these sets.",
        "The Volume page shows your next milestone: its projected date, how far to go, and your progress.",
    )),
    Release("0.1.1", date(2026, 12, 25), "More accurate weights", (
        "Barbell movements show the weight of the whole bar, matching the number on your Tonal.",
        "Off-machine movements, like burpees and pushups, no longer show a weight, volume or 1RM.",
        "Sets you skipped are left out of set lists, exports and muscle balance.",
        "Strength Scores and total volume count up or down to show what your last workout changed.",
        "Export your workouts as a CSV file, one row per set, or your movements, with your last time, best 1RM and "
        "recent trend for each. Both follow the filters you've set on the page.",
        "The About page shows the version and when it was last updated.",
    )),
    Release("0.1.0", date(2026, 12, 22), "Tonal Planner goes live", (
        "Tonal Planner opens to everyone at tonalplanner.fit.",
        "Menus are grouped into History, Progress and Plan.",
        "Pages fit phones better, and there's an icon for your phone's home screen.",
        "A Plan button on each finished workout opens its plan, ready to do again.",
        "New About and Contact sections.",
    )),
    Release("0.0.3", date(2026, 12, 21), "Workout library and Plan Workout", (
        "Browse Tonal's workouts in the Library: filter by coach, type, level or release date, see "
        "which you've done, and find workouts by the movements in them.",
        "Plan Workout shows every set of a workout with suggested weights, based on your best and your last session. "
        "Save it as an image or print it.",
        "Up next on the dashboard shows the next workouts on your Tonal calendar, and today's Daily Lift.",
        "Schedule a workout on your Tonal calendar for any of the next seven days.",
        "Copy a workout into the custom builder, and edit or delete the customs you already have.",
        "Suggested weights in the custom builder.",
        "Drop sets no longer count toward your Best 1RM or PRs.",
    )),
    Release("0.0.2", date(2026, 12, 20), "Custom workout builder and Weight to match", (
        "Build a custom workout, with different reps for each set if you like, and send it to your Tonal.",
        "Weight to match: the weight to set for 6 to 15 reps in each weight mode, worked out from your best lift or "
        "your last one.",
        "The Volume page charts your total weight lifted, with milestones and a projected date for the next.",
        "The Balance page shows where your training goes: push and pull, upper and lower, and each muscle group.",
    )),
    Release("0.0.1", date(2026, 12, 19), "Your training history", (
        "The first version, with every movement and workout you've done, down to each set.",
        "Charts of your 1RM, volume and weight for each movement.",
        "Strength Score history, and which lifts are climbing or have stalled.",
        "A calendar of every day you've trained.",
        "Pages for your programs and coaches.",
    )),
)
