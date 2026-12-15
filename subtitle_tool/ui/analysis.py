"""오래 걸리는 분석을 별도 프로세스에서 돌리고 진행률 화면을 갱신하는 동작.

화면은 progress, percent, progress_info, stage_labels, show_progress(bool), say(message)를 갖고
stages(단계 이름), ranges(단계별 전체 진행률 구간), stage_of(message), finished(value)를 정한다.
"""
import multiprocessing
import queue
import time
from tkinter import messagebox


class Analysis:
    failure_title = "분석하지 못했습니다"

    def _init_analysis(self):
        self.process = None
        self.queue = None
        self.started = 0.0
        self.pending: list[str] = []  # after 예약

    def run_in_process(self, target, args, first_message: str):
        context = multiprocessing.get_context("spawn")
        self.queue = context.Queue()
        self.process = context.Process(target=target, args=(*args, self.queue), daemon=True)
        self.process.start()
        self.started = time.monotonic()
        self.show_progress(True)
        self._report(first_message)
        self._later(200, self._poll)

    def destroy(self):
        self._kill()
        for job in self.pending:
            self.after_cancel(job)
        super().destroy()

    def can_leave(self) -> bool:
        if self.process:
            if not messagebox.askyesno("분석 중", "분석을 취소하고 나갈까요?", parent=self):
                return False
            self.cancel()
        return super().can_leave()

    def _later(self, delay, action):
        def run():
            self.pending.remove(job)
            action()

        job = self.after(delay, run)
        self.pending.append(job)

    def _report(self, message: str):
        self.say(message)
        if not self.process:
            return
        stage, share = self.stage_of(message)
        low, high = self.ranges[stage]
        percent = low + (high - low) * share
        self.progress.configure(value=percent)
        self.percent.configure(text=f"{percent:.0f}%")
        for index, (mark, label, state) in enumerate(self.stage_labels):
            done, now = index < stage, index == stage
            mark.configure(text="✓" if done else "●" if now else "○")
            label.configure(style="TLabel" if now else "Meta.TLabel")
            state.configure(text="끝" if done else f"{share:.0%}" if now and share else "진행" if now else "대기")
        self._tick()

    def _tick(self):
        """지난 시간과, 어느 정도 진행된 뒤에는 남은 시간을 보여 준다."""
        elapsed = int(time.monotonic() - self.started)
        percent = float(self.progress.cget("value"))
        parts = [f"{elapsed // 60}분 {elapsed % 60:02}초 지남"]
        if percent >= 10:
            left = elapsed * (100 - percent) / percent
            parts.insert(0, f"약 {round(left / 60)}분 남음" if left >= 60 else "1분 안에 끝남")
        self.progress_info.configure(text="  ·  ".join(parts))

    def _poll(self):
        if not self.process:
            return
        self._tick()
        alive = self.process.is_alive()  # 큐를 비우기 전에 확인해야 마지막 결과를 놓치지 않는다
        try:
            while True:
                kind, value = self.queue.get(timeout=0.5) if not alive else self.queue.get_nowait()
                if kind == "progress":
                    self._report(value)
                    continue
                self._kill()
                if kind == "done":
                    self.finished(value)
                else:
                    self._report("분석하지 못했습니다.")
                    messagebox.showerror(self.failure_title, value, parent=self)
                return
        except queue.Empty:
            pass
        if not alive:
            self._kill()
            self._report("분석이 중간에 끝났습니다. 메모리가 부족하지 않은지 확인하고 다시 시도하세요.")
            return
        self._later(200, self._poll)

    def _kill(self):
        if self.process:
            if self.process.is_alive():
                self.process.join(timeout=1)
            if self.process.is_alive():
                self.process.terminate()
            self.process = None
            self.show_progress(False)

    def cancel(self):
        if self.process:
            self.process.terminate()
            self._kill()
            self._report("분석을 취소했습니다.")
