// SPDX-License-Identifier: GPL-3.0-or-later

function flame(ctx) {
  const sparks = [];
  let drift = 0;
  function paint(x, y, width, height, color) {
    ctx.fillStyle = color;
    ctx.fillRect(Math.round(x), Math.round(y), width, height);
  }

  function tick() {
    drift = drift * .75 + Math.random() * .5 - .25;
    for (const side of [-1, 0, 1]) {
      const height = side ? 4 + Math.random() * 4 : 10 + Math.random() * 3;
      sparks.push({ x: 9 + 3 * side, y: 13, top: 13 - height, side });
    }
    if (Math.random() < .12) {
      sparks.push({ x: Math.random() < .5 ? 3 : 14, y: 8, top: 0, ember: true });
    }
    ctx.clearRect(0, 0, 18, 14);
    for (const spark of sparks) {
      spark.x += drift + Math.random() * .6 - .3;
      spark.y -= 1 + Math.random() * .6;
      if (spark.ember) {
        paint(spark.x, spark.y, 1, 1, spark.y > 4 ? "#ffdf75" : "#f38021");
      } else {
        const radius = spark.side || spark.y < 5 ? 1 : 2;
        paint(spark.x - radius, spark.y, 2 * radius, 3, "#cf4016");
        paint(spark.x - radius, spark.y + 1, 2 * radius, 2, "#ff751a");
        if (!spark.side) paint(spark.x - 1, spark.y + 2, 2, 2, "#ffad1e");
      }
    }
    for (let i = sparks.length - 1; i >= 0; i--) {
      if (sparks[i].y <= sparks[i].top + 1) sparks.splice(i, 1);
    }
    paint(5, 11, 8, 3, "#ff8a1b");
    paint(6, 10, 6, 4, "#ffbd24");
    paint(7, 12, 4, 2, "#fff6af");
    paint(8, 9, 2, 3, "#fff6af");
  }

  // Fill the rising trails before swapping out the static sprite.
  for (let i = 0; i < 10; i++) tick();
  return tick;
}

function lightJewels(reduced) {
  const visible = new Set();
  const glint = document.createElement("div");
  glint.className = "glint";
  let timer;
  function sync() {
    clearTimeout(timer);
    glint.remove();
    if (reduced.matches || document.hidden || !visible.size) return;
    timer = setTimeout(() => {
      const targets = [...visible];
      targets[Math.floor(Math.random() * targets.length)].append(glint);
    }, 1800 + Math.random() * 3200);
  }
  glint.addEventListener("animationend", sync);
  reduced.addEventListener("change", sync);
  document.addEventListener("visibilitychange", sync);
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (entry.intersectionRatio === 1) visible.add(entry.target);
      else visible.delete(entry.target);
    }
    sync();
  }, { threshold: 1 });
  for (const target of document.querySelectorAll(".ruby, #treasure")) observer.observe(target);
}

export function lightTorches() {
  if (!window.IntersectionObserver) return;
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const canvases = [...document.querySelectorAll(".torch canvas")];
  const contexts = canvases.map(canvas => canvas.getContext("2d"));
  if (contexts.some(ctx => !ctx)) return;
  lightJewels(reduced);
  let visible = false;
  let timer;
  function sync() {
    clearInterval(timer);
    const play = visible && !document.hidden && !reduced.matches;
    if (play) {
      const flames = contexts.map(flame);
      timer = setInterval(() => flames.forEach(tick => tick()), 95);
    }
    for (const canvas of canvases) canvas.hidden = !play;
  }
  reduced.addEventListener("change", sync);
  document.addEventListener("visibilitychange", sync);
  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  }).observe(document.querySelector(".brand"));
}
