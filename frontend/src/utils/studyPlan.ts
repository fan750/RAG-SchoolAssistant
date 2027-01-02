import type { WorkloadEvent } from "../api/campusStats";
import type { StudyPressure } from "./studyPressure";

const minute = 60_000;

export function studyPlan(pressure: StudyPressure, events: readonly WorkloadEvent[], minutes: number) {
  const exams = events.filter(event => event.kind === "exam" && pressure.days.some(day => event.date === day.date));
  const tasks = [
    ...pressure.assignments.map(({ item, dueAt }) => ({
      title: item.title, deadline: Date.parse(dueAt), assignment: item.id,
    })),
    ...exams.map(exam => ({
      title: "复习 · " + exam.title, deadline: Date.parse(exam.date + "T00:00:00+08:00"), assignment: null,
    })),
  ].sort((a, b) => a.deadline - b.deadline);

  // 学期课业只有考试日期，整天留给考试。转校区的空档留给通勤。
  const slots = pressure.days.flatMap(day => {
    if (exams.some(exam => exam.date === day.date)) return [];
    const midnight = Date.parse(day.date + "T00:00:00+08:00");
    return day.gaps.flatMap(gap => {
      const start = Date.parse(day.date + "T" + gap.start + ":00+08:00");
      const end = start + gap.minutes * minute;
      if (day.transfers.some(change => {
        const arrival = midnight + change.arrival * minute;
        return start < arrival && end > arrival - change.minutes * minute;
      })) return [];
      const available = [];
      for (let time = start; time + minutes * minute <= end; time += (minutes + 10) * minute) {
        available.push({ start: time, end: time + minutes * minute });
      }
      return available;
    });
  });

  return tasks.map(task => {
    const slot = slots[0];
    return { ...task, slot: slot && slot.end <= task.deadline ? slots.shift() : undefined };
  });
}
