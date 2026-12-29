package org.aetherstudio.health;

import java.util.BitSet;

/** Both save actions use the same reviewed, fixed-vocabulary rows. */
final class Review {
    final Table workouts;
    final Table recovery;
    final String omissions;

    Review(ExportData.Preview preview) {
        workouts = new Table(preview.workouts, preview.workoutCount, true);
        recovery = new Table(preview.recovery, preview.recoveryCount, false);
        omissions = (preview.mergedWorkouts > 0
            ? "\nDuplicate workouts merged  ·  " + preview.mergedWorkouts : "")
            + (preview.omitted > 0
                ? "\nOmitted " + preview.omitted + " incomplete, unstaged or out-of-range items." : "");
    }

    boolean empty() {
        return workouts.count() + recovery.count() == 0;
    }

    static final class Table {
        private final String header;
        private final String[] rows;
        private final BitSet included;
        private final boolean workouts;

        Table(String csv, int count, boolean workouts) {
            String[] parts = csv.split("\r\n", -1);
            if (count < 0 || count > ExportData.MAX_ROWS || parts.length != count + 2
                || !parts[parts.length - 1].isEmpty()) {
                throw new IllegalArgumentException("Invalid table size.");
            }
            this.workouts = workouts;
            header = parts[0];
            rows = new String[count];
            for (int i = 0; i < count; i++) rows[i] = parts[i + 1];
            included = new BitSet(count);
            included.set(0, count);
        }

        int size() {
            return rows.length;
        }

        int count() {
            return included.cardinality();
        }

        boolean included(int index) {
            return included.get(index);
        }

        void select(int index, boolean checked) {
            if (index < 0 || index >= size()) throw new IndexOutOfBoundsException();
            included.set(index, checked);
        }

        String label(int index) {
            String[] fields = rows[index].split(",", -1);
            if (workouts) return fields[0] + "\n" + fields[1] + "  ·  " + fields[3] + " min";
            StringBuilder text = new StringBuilder(fields[0]);
            if (!fields[1].isEmpty()) text.append("\nSleep  ").append(fields[1]).append(" min");
            if (!fields[2].isEmpty()) text.append("\nResting heart rate  ").append(fields[2]).append(" bpm");
            if (!fields[3].isEmpty()) text.append("\nHRV  ").append(fields[3]).append(" ms");
            return text.toString();
        }

        String csv() {
            if (count() == 0) throw new IllegalArgumentException("Select at least one row.");
            StringBuilder csv = new StringBuilder(header).append("\r\n");
            for (int i = 0; i < rows.length; i++) {
                if (included.get(i)) csv.append(rows[i]).append("\r\n");
            }
            return csv.toString();
        }
    }
}
