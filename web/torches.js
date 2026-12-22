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

export function openTreasure(chest) {
  chest.hidden = false;
  const ctx = chest.querySelector("canvas").getContext("2d");
  if (!ctx || !window.IntersectionObserver) return () => { chest.hidden = true; };

  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const outside = chest.querySelector(".outside");
  const inside = chest.querySelector(".inside");
  const opening = [1, 1, 1, .85, .55, .25, -.25, -.65, -.9, -1];
  const colors = [["#cb7aff", "#823cee"], ["#77deff", "#3f80ff"], ["#fff48d", "#ffad29"]];
  const sparks = [];
  let visible = false;
  let timer, frame = 0;

  function lid(angle) {
    // Fold the two faces about the same hinge in the chest's 32px grid.
    outside.setAttribute("transform", `translate(0 12) scale(1 ${Math.max(0, angle)}) translate(0 -12)`);
    inside.setAttribute("transform", `translate(0 12) scale(1 ${Math.max(0, -angle)}) translate(0 -12)`);
  }

  function scatter(count) {
    for (let i = 0; i < count; i++) {
      const side = Math.random() < .5 ? -1 : 1;
      sparks.push({
        age: 0, life: 14 + Math.floor(Math.random() * 12),
        x: 48 + side * Math.random() * 8, range: side * (9 + Math.random() * 29),
        rise: 7 + Math.random() * 12, star: Math.random() < .18,
        color: colors[Math.floor(Math.random() * colors.length)],
      });
    }
  }

  function tick() {
    if (frame < opening.length) lid(opening[frame]);
    if (frame === 6) scatter(30);
    if (frame === 9) scatter(12);
    if (frame < opening.length) frame++;
    else scatter(Math.random() < .4 ? 2 : 1);
    ctx.clearRect(0, 0, 96, 39);
    for (let i = sparks.length - 1; i >= 0; i--) {
      const spark = sparks[i];
      const t = ++spark.age / spark.life;
      const x = Math.round(spark.x + spark.range * t);
      const y = Math.round(21 - spark.rise * 4 * t * (1 - t) + 6 * t * t);
      ctx.fillStyle = spark.color[t > .72 ? 1 : 0];
      if (spark.star && t > .3 && t < .56) {
        ctx.fillRect(x - 1, y, 3, 1);
        ctx.fillRect(x, y - 2, 1, 5);
        ctx.fillStyle = "#fffde1";
      }
      ctx.fillRect(x, y, 1, 1);
      if (t >= 1) sparks.splice(i, 1);
    }
  }

  function sync() {
    clearInterval(timer);
    if (reduced.matches) {
      lid(-1);
      frame = opening.length;
      sparks.length = 0;
      ctx.clearRect(0, 0, 96, 39);
    } else if (visible && !document.hidden) {
      timer = setInterval(tick, 65);
    }
  }
  const observer = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    sync();
  });
  lid(1);
  sync();
  observer.observe(chest);
  reduced.addEventListener("change", sync);
  document.addEventListener("visibilitychange", sync);
  return () => {
    chest.hidden = true;
    clearInterval(timer);
    observer.disconnect();
    reduced.removeEventListener("change", sync);
    document.removeEventListener("visibilitychange", sync);
    ctx.clearRect(0, 0, 96, 39);
  };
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
