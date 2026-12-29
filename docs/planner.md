# Today and the local planner

Aether Full opens on **Today**. The rail links the calendar, daily logs and focus timer to the same set of saved records. Choose **Assistant** for chat, Committee, Inbox, Obsidian and other AI tools. The **Today** link in the Assistant sidebar returns to the dashboard.

![A sample day with local entries](screenshots/full-today.png)

## Capture your day

Choose the date above the greeting or use the date strip below the dashboard. **Back to today** returns to the current date. The selected date anchors the quick entry box. Try these individually.

- `Call the dentist tomorrow at 10am and walk at 6pm` opens proposed calendar entries. Review each date, name and time.
- `6 oz of chicken breast` opens a [local nutrient estimate](nutrition.md). Check the preparation and serving size before logging.
- `12 fl oz water` opens a water entry. The water card also has buttons for common amounts. Use Nutrition to review the daily log and adjust the displayed unit and goal.

**Add** uses local rules first. The sparkle button opens **Plan with AI**. Choose the kind of draft, select a local or cloud model, and review the prompt and any model settings. A cloud request needs approval. Downloaded GGUFs appear as active or temporary. A temporary launch shows a memory check and asks permission before stopping an existing local model. Aether checks structured model responses and asks you to review suggested items before saving. If the model misunderstands a date or portion, edit the item or enter it manually.

## Schedule and routines

- **Calendar** shows the selected month, planned meals, tasks, workouts and daily log indicators. Select a day to see its agenda or open the matching day in another tool. Use **New event** and choose a one-time, daily or weekly schedule. Repeating entries are individual saved occurrences. Review the dates before adding them.
- **Habits** tracks a daily habit from its chosen start date. Check individual days and inspect streaks. A future date cannot be marked complete.
- **Focus** offers 25, 50 and 90 minute timers and a custom duration. Pause, resume or cancel an active timer. A completed timer creates a focus record. Keep the desktop running until it finishes.
- From an opened Inbox message or an Obsidian note, choose the calendar action for an editable event draft. Check the subject, date, time and any copied text before saving. The calendar uses local dates and times. It has no remote calendar connection or background notification service.

## Food and training

- **Nutrition** supports manual entry, a local food reference, a reviewed local or cloud AI estimate and [offline English label recognition](label-parsing.md). Verify the units and the number of servings against the label. The app does not send label images to a model.
- **[Meal plan](meals.md)** can fill open slots using saved recipes, starter recipes or a reviewed AI draft. It compares portions with your goals and estimates groceries after checking pantry quantities and dates. Use **Log** in Meal plan or Calendar to review a serving before adding it to Nutrition.
- **[Workouts](workouts.md)** schedules training and records completed sessions. **[Insights](insights.md)** shows activity and recovery history. The source package also includes optional phone companions for manual Apple Health and Health Connect transfers. No direct watch pairing or always-on health sync is included.
- **[Journal](journal.md)** connects dated entries with an optional reflection request. Choose what the AI will see.

These tools organize self-reported information. Nutrition calculations are estimates, and model responses can be inaccurate. Check allergies and medical, exercise and dietary decisions with an appropriate professional.

## Storage

The standard local planner database is `~/.aether/planner.sqlite3`. [Protected profiles](profiles.md) keep their own encrypted planner snapshots. Protect the device and backups. Closing the app and clearing the AI session leave saved planner records intact. Use the planner data controls in **Privacy & keys** to delete the active planner’s records, including saved preferences and pantry stock. Exported files and copies in other apps remain separate. See [Security and privacy](../SECURITY.md).
