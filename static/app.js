let sessionId = null;
let currentQuestion = null;
let nextQuestionCache = null;

const jobTitleEl = document.getElementById("jobTitle");
const levelEl = document.getElementById("level");

const startBtn = document.getElementById("startBtn");
const sessionInfo = document.getElementById("sessionInfo");

const qaCard = document.getElementById("qaCard");
const questionText = document.getElementById("questionText");
const questionMeta = document.getElementById("questionMeta");
const answerBox = document.getElementById("answerBox");
const submitBtn = document.getElementById("submitBtn");
const statusEl = document.getElementById("status");

const resultCard = document.getElementById("resultCard");
const scoreEl = document.getElementById("score");
const rubricEl = document.getElementById("rubric");
const strengthsEl = document.getElementById("strengths");
const improvementsEl = document.getElementById("improvements");
const betterAnswerEl = document.getElementById("betterAnswer");
const nextBtn = document.getElementById("nextBtn");

const improveBtn = document.getElementById("improveBtn"); // may be null

function setLoading(isLoading, msg = "") {
  startBtn.disabled = isLoading;
  submitBtn.disabled = isLoading;
  nextBtn.disabled = isLoading;
  if (improveBtn) improveBtn.disabled = isLoading;
  statusEl.textContent = msg;
}

function renderQuestion(q) {
  currentQuestion = q;
  qaCard.style.display = "block";
  resultCard.style.display = "none";

  answerBox.value = "";
  questionText.textContent = q.question;
  questionMeta.textContent = `${q.category} • ${q.difficulty}`;

  // clear old improved answer
  betterAnswerEl.textContent = "";
}

function renderEvaluation(ev) {
  resultCard.style.display = "block";
  scoreEl.textContent = ev.score;

  rubricEl.innerHTML = "";
  const rb = ev.rubric_breakdown || {};
  ["clarity", "structure", "relevance", "depth", "examples"].forEach((k) => {
    const li = document.createElement("li");
    li.textContent = `${k}: ${rb[k] ?? "-"}/2`;
    rubricEl.appendChild(li);
  });

  strengthsEl.innerHTML = "";
  (ev.strengths || []).forEach((s) => {
    const li = document.createElement("li");
    li.textContent = s;
    strengthsEl.appendChild(li);
  });

  improvementsEl.innerHTML = "";
  (ev.improvements || []).forEach((s) => {
    const li = document.createElement("li");
    li.textContent = s;
    improvementsEl.appendChild(li);
  });

  // We removed better_answer from Evaluation; keep this empty until user clicks Improve
  betterAnswerEl.textContent = "";
}

function renderFinalSession(summary) {
  // hide question area
  qaCard.style.display = "none";
  resultCard.style.display = "block";

  // show average score
  scoreEl.textContent = summary.average_score;

  // show rubric averages
  rubricEl.innerHTML = "";
  const ra = summary.rubric_average || {};
  Object.entries(ra).forEach(([k, v]) => {
    const li = document.createElement("li");
    li.textContent = `${k}: ${v}/2 (avg)`;
    rubricEl.appendChild(li);
  });

  // clear lists
  strengthsEl.innerHTML = "";
  improvementsEl.innerHTML = "";

  betterAnswerEl.textContent = `Session completed (${summary.total_questions} questions).`;
  nextQuestionCache = null;
}

startBtn.addEventListener("click", async () => {
  const job_title = jobTitleEl.value.trim();
  const level = levelEl.value;

  if (!job_title) {
    alert("اكتب اسم الوظيفة");
    return;
  }

  setLoading(true, "Generating first question...");
  try {
    const r = await fetch("/api/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ job_title, level }),
    });

    if (!r.ok) throw new Error(await r.text());
    const data = await r.json();

    sessionId = data.session_id;
    sessionInfo.textContent = `Session: ${sessionId}`;
    renderQuestion(data.first_question);
  } catch (e) {
    alert("Error: " + e.message);
  } finally {
    setLoading(false, "");
  }
});

submitBtn.addEventListener("click", async () => {
  if (!sessionId || !currentQuestion) return;

  const user_answer = answerBox.value.trim();
  if (!user_answer) {
    alert("اكتب إجابتك");
    return;
  }

  setLoading(true, "Evaluating...");
  try {
    const r = await fetch("/api/answer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, user_answer }),
    });

    if (!r.ok) throw new Error(await r.text());
    const data = await r.json();

    // Final session case
    if (data.final_session) {
      renderFinalSession(data);
      return;
    }

    // Normal case
    renderEvaluation(data.evaluation);
    nextQuestionCache = data.next_question;
  } catch (e) {
    alert("Error: " + e.message);
  } finally {
    setLoading(false, "");
  }
});

nextBtn.addEventListener("click", () => {
  if (!nextQuestionCache) return;
  renderQuestion(nextQuestionCache);
  nextQuestionCache = null;
});

if (improveBtn) {
  improveBtn.addEventListener("click", async () => {
    if (!currentQuestion) return;

    // Prefer the last submitted answer (currently in textarea)
    const user_answer = answerBox.value.trim();
    if (!user_answer) {
      alert("اكتب إجابتك أولاً ثم اطلب تحسينها");
      return;
    }

    setLoading(true, "Generating improved answer...");
    try {
      const r = await fetch("/api/better-answer", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question: currentQuestion.question,
          user_answer,
        }),
      });

      if (!r.ok) throw new Error(await r.text());
      const data = await r.json();
      betterAnswerEl.textContent = data.better_answer || "";
    } catch (e) {
      alert("Error: " + e.message);
    } finally {
      setLoading(false, "");
    }
  });
}