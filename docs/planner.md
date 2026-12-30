# Today and the local planner

Aether Full opens on **Today**. The rail links the calendar, daily logs and focus timer to the same set of saved records. Choose **Assistant** for chat, Committee, Inbox, Obsidian and other AI tools. The **Today** link in the Assistant sidebar returns to the dashboard.

![A sample day with local entries](screenshots/full-today.png)

## Arrange Today

Choose **Customize** to show or hide Schedule, Water, Nutrition, Habits, Focus, Meal plan, Workouts and Recovery. Move a checked widget up or down to change both its visual position and its keyboard order. Keep at least one checked. **Save layout** applies the arrangement to every date in this planner. **Restore defaults** previews the original five widgets. Cancel leaves your saved layout alone.

**Daily briefing** shows open events for the selected date, highlights overlaps and links to your daily records. Open any summary to see its source. The overview works offline.

If there are open events, **Brief with AI** can help plan the day. Its request starts with the date and times of up to 40 open events. Titles stay out unless you check **Include event titles**. Event notes, workouts, journal entries and health logs stay out. Review any instructions you add, including your global ones, and check **Review exact prompt**. Cloud requests use **Calendar & planning** in Privacy & keys and require approval. AI suggestions never reschedule an event.

![Customize Today with water moved to the first position](screenshots/full-today-layout.png)

## Capture your day

Choose the date above the greeting or use the date strip below the dashboard. **Back to today** returns to the current date. The selected date anchors the quick entry box. Try these individually.

- `Call the dentist tomorrow at 10am and walk at 6pm` opens proposed calendar entries. Review each date, name and time.
- `Gym every Monday at 6pm` or `Take vitamins every day at 8am` opens a repeating event. Check the first date and set the number of occurrences before saving. Quick entry asks you to change other patterns, such as `every weekday` or `every month`.
- `Remind me to call the dentist tomorrow at 10am` or `Remind me in 20 minutes to check the oven` opens an event with a [reminder](#reminders) already set. Add a start time if you left one out.
- `6 oz of chicken breast` opens a [local nutrient estimate](nutrition.md). Check the preparation and serving size before logging.
- `12 fl oz water` opens a water entry. The water card also has buttons for common amounts. Use Nutrition to review the daily log and adjust the displayed unit and goal.

**Add** uses local rules first. The sparkle button opens **Plan with AI**. Choose the kind of draft, select a local or cloud model, and review the prompt and any model settings. A cloud request needs approval. Downloaded GGUFs appear as active or temporary. A temporary launch shows a memory check and asks permission before stopping an existing local model. Aether checks structured model responses and asks you to review suggested items before saving. If the model misunderstands a date or portion, edit the item or enter it manually.

## Schedule and routines

- **Calendar** shows the selected month, planned meals, tasks, workouts and daily log indicators. Select a day to see its agenda or open the matching day in another tool. Use **New event** and choose a one-time, daily or weekly schedule. Repeating entries are individual saved occurrences. Review the dates before adding them.
- **Habits** tracks a daily habit from its chosen start date. Check individual days and inspect streaks. A future date cannot be marked complete.
- **Focus** offers 25, 50 and 90 minute timers and a custom duration. Pause, resume or cancel an active timer. A completed timer creates a focus record. Keep the desktop running until it finishes. A profile lock does not stop the timer. If it finishes while the profile is locked, the session is recorded on the day it ended when you unlock.
- From an opened Inbox message or an Obsidian note, choose the calendar action for an editable event draft. Check the subject, date, time and any copied text before saving. The calendar uses local dates and times. It has no remote calendar connection. [Reminders](#reminders) work only while Aether is running.

### Reminders

Add or edit an event and choose a **Reminder**, from the start time up to one day before. The event needs a start time. Each occurrence of a repeating event gets its own reminder. Existing events have none until you add one.

When a reminder is due, a panel in the Aether window names the event. It stays until you choose **Dismiss** or **Snooze 10 min**. **Open day** shows that date in Calendar. If a form is open, finish or close it to use the panel. Aether also asks your desktop to show a notification. The notification does not name the event unless you turn on **Calendar → Reminders → Show event titles in desktop notifications**. Your system may show notifications on its lock screen and keep a history of them, so leave titles off if others can see your screen.

| Situation | What happens |
| --- | --- |
| Aether is minimized or behind other windows | The notification appears, and the window is marked in the taskbar where the system supports it. |
| The protected profile is locked | A notification says only that a reminder is due. Unlock to see which one. Only the due times stay in memory. Opening another workspace forgets them. |
| The computer was asleep | The reminder appears within seconds of waking, marked with the time it was due. |
| Aether was closed, or restarted and still at the profile picker | Nothing alerts. Reminders missed in the last 7 days are listed when you open that workspace. Older ones are dropped. |
| You move, complete or delete the event | The reminder follows the new time, stays quiet while the event is complete, or is removed. |

Reminders cannot wake a computer, start Aether, reach your phone or alert for a workspace that is not open. Alerts can arrive a few seconds after the minute. They follow the computer’s local clock, so a 9 AM event alerts at 9 AM local time. If you change the time zone while Aether is open, restart it so the calendar and quick entry follow too. Do not rely on them for medication, emergencies or anything where a missed alert would cause harm.

Use **Calendar → Reminders** to see what is coming up and send a test notification. If the test does not appear, check notification permission and focus or do-not-disturb settings in your system. Some Linux desktops, including GNOME without a tray extension, do not offer notifications to Aether. The panel in the window still works there.

### Review overlapping events

A **!** on a calendar date flags overlapping open events. Choose **Review overlaps** in the agenda. **Try** opens an editable draft for the next available time on that day, keeping the duration where known. Review the draft and choose **Save changes** to move one event.

Only open events with start times reserve space. A start without an end reserves one minute. An event ending at 10 am and one starting at 10 am fit side by side. Calendar checks all proposed dates, including repeats, quick additions, AI drafts and reopened events. If two overlap, change a time or select **Keep these overlaps when saving** and save again. A change to the draft resets that choice.

## Food and training

- **Nutrition** supports manual entry, a local food reference, a reviewed local or cloud AI estimate and [offline English label recognition](label-parsing.md). Verify the units and the number of servings against the label. The app does not send label images to a model.
- **[Meal plan](meals.md)** can fill open slots using saved recipes, starter recipes or a reviewed AI draft. It compares portions with your goals and estimates groceries after checking pantry quantities and dates. Use **Log** in Meal plan or Calendar to review a serving before adding it to Nutrition.
- **[Workouts](workouts.md)** schedules training and records completed sessions. **[Insights](insights.md)** shows activity and recovery history. The source package also includes optional phone companions for manual Apple Health and Health Connect transfers. No direct watch pairing or always-on health sync is included.
- **[Journal](journal.md)** connects dated entries with an optional reflection request. Choose what the AI will see.

These tools organize self-reported information. Nutrition calculations are estimates, and model responses can be inaccurate. Check allergies and medical, exercise and dietary decisions with an appropriate professional.

## Storage

Standard uses the local database `~/.aether/planner.sqlite3`. A [protected profile](profiles.md) keeps its own encrypted planner. Protect your device account and backups with disk encryption. Reminder times are kept separately in `~/.aether/reminders.json`, or inside the protected profile. That file has event IDs and times, never event names. Earlier versions and Aether Base leave reminders in place but do not alert. Closing the app and clearing the AI session leave saved planner records intact. **Erase planner** in **Privacy & keys** removes the current planner records, including meal preferences and pantry stock, and resets goals, reminders and the Today layout. The confirmation names the workspace that will change. Erasing the planner in a protected copy leaves Standard untouched. Erasing Standard leaves protected copies untouched. Neither action changes older backups, exported files or copies in other apps. See [Security and privacy](../SECURITY.md).
