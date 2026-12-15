document.addEventListener("click", e => {
  const b = e.target.closest(".blank");
  if (b) b.classList.toggle("on");
  const o = e.target.closest(".opt");
  if (!o) return;
  const q = o.closest(".mcq");
  if (q.classList.contains("done")) return;
  q.classList.add("done", o.dataset.ok === "1" ? "right" : "wrong");
  o.classList.add("picked");
  q.querySelectorAll(".opt").forEach(x => { x.disabled = true; if (x.dataset.ok === "1") x.classList.add("correct"); });
  const s = document.querySelector(".score");
  if (s) {
    const done = document.querySelectorAll(".mcq.done").length, right = document.querySelectorAll(".mcq.right").length;
    s.textContent = `${right} / ${done} correct` + (done == s.dataset.total ? " · all done" : "");
  }
});
