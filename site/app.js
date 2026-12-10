document.addEventListener("click", e => {
  const b = e.target.closest(".blank");
  if (b) b.classList.toggle("on");
});
