import { computed, onScopeDispose, shallowRef, watch, type Ref } from "vue";
import {
  fetchStudentBoard, useStudentPrefs,
  type StudentBoardData, type StudentPrefsState, type TimetableWeekMode,
} from "../api/studentBoard";
import { searchBoard, type SearchBoards } from "../utils/boardSearch";

type DemoBoard = (week: TimetableWeekMode, prefs: StudentPrefsState) => StudentBoardData;
const workbench = shallowRef<{ board: StudentBoardData | null; demo?: DemoBoard | undefined }>();

export function shareSearchBoard(board: Ref<StudentBoardData>, loading: Ref<boolean>, error: Ref<string | null>, demo?: DemoBoard) {
  watch([board, loading, error], ([data, busy, failed]) => {
    workbench.value = busy ? undefined : { board: failed ? null : data, demo };
  }, { immediate: true });
  onScopeDispose(() => { workbench.value = undefined; });
}

export function useBoardSearch(query: Ref<string>, open: Ref<boolean>, authVersion: Ref<number>) {
  const { prefs } = useStudentPrefs();
  const fetched = shallowRef<SearchBoards>({});
  const result = computed(() => {
    if (!open.value) return null;
    const boards = { ...fetched.value };
    const shared = workbench.value?.board;
    if (shared) boards[shared.weekTimetable.weekMode] = shared;
    return searchBoard(query.value, boards, new Date());
  });

  watch([open, authVersion, () => prefs.value.demoMode], () => { fetched.value = {}; });
  watch([authVersion, () => prefs.value.demoMode], () => { workbench.value = undefined; });
  watch([() => result.value?.load, authVersion, () => prefs.value.demoMode], async ([week, , demo], _, onCleanup) => {
    if (!week) return;
    const controller = new AbortController();
    onCleanup(() => controller.abort());
    const reply = await fetchStudentBoard({ week, demo }, { signal: controller.signal });
    if (controller.signal.aborted) return;
    const fallback = demo && workbench.value?.demo;
    const data = reply.ok ? reply.value : fallback ? fallback(week, prefs.value) : null;
    fetched.value = { ...fetched.value, [week]: data };
  });
  return result;
}
