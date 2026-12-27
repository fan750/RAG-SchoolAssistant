export interface TimetableSectionSlot {
  readonly section: number;
  readonly startTime: string;
  readonly endTime: string;
}

export const TONGJI_SECTIONS: readonly TimetableSectionSlot[] = [
  { section: 1, startTime: "08:00", endTime: "08:45" },
  { section: 2, startTime: "08:50", endTime: "09:35" },
  { section: 3, startTime: "10:00", endTime: "10:45" },
  { section: 4, startTime: "10:50", endTime: "11:35" },
  { section: 5, startTime: "13:30", endTime: "14:15" },
  { section: 6, startTime: "14:20", endTime: "15:05" },
  { section: 7, startTime: "15:30", endTime: "16:15" },
  { section: 8, startTime: "16:20", endTime: "17:05" },
  { section: 9, startTime: "18:30", endTime: "19:15" },
  { section: 10, startTime: "19:20", endTime: "20:05" },
  { section: 11, startTime: "20:10", endTime: "20:55" },
  { section: 12, startTime: "21:00", endTime: "21:45" },
] as const;
