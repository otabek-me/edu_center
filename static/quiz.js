(() => {
  const app = document.querySelector("#quiz-app");
  if (!app) return;

  const quizId = app.dataset.quizId;
  const competitionId = app.dataset.competitionId;
  const quizUrl = competitionId
    ? `/api/v1/competitions/${competitionId}/quiz/`
    : `/api/v1/quizzes/${quizId}/`;
  const startUrl = competitionId
    ? `/api/v1/competitions/${competitionId}/attempts/`
    : `/api/v1/quizzes/${quizId}/attempts/`;
  const stateUrl = competitionId
    ? `/api/v1/competitions/${competitionId}/state/`
    : `/api/v1/quizzes/${quizId}/attempts/`;
  const title = document.querySelector("#quiz-title");
  const description = document.querySelector("#quiz-description");
  const message = document.querySelector("#quiz-message");
  const timer = document.querySelector("#quiz-timer");
  const questions = document.querySelector("#quiz-questions");
  const startButton = document.querySelector("#quiz-start");
  const submitButton = document.querySelector("#quiz-submit");
  const result = document.querySelector("#quiz-result");
  const csrfToken = document.querySelector("[name=csrfmiddlewaretoken]").value;
  let quiz;
  let attempt;
  let timerInterval;
  let submitting = false;

  async function api(url, options = {}) {
    const headers = { Accept: "application/json" };
    if (options.body) headers["Content-Type"] = "application/json";
    if (options.method && options.method !== "GET") headers["X-CSRFToken"] = csrfToken;
    const response = await fetch(url, {
      credentials: "same-origin",
      ...options,
      headers: { ...headers, ...options.headers },
    });
    const data = response.status === 204 ? null : await response.json();
    if (!response.ok) {
      const error = data && (data.detail || data.non_field_errors);
      throw new Error(Array.isArray(error) ? error.join(" ") : error || "So‘rov bajarilmadi.");
    }
    return data;
  }

  function showMessage(text) {
    message.textContent = text;
  }

  function questionAnswer(question) {
    const element = document.createElement("section");
    element.className = "course-card";
    element.dataset.questionId = question.id;

    const fieldset = document.createElement("fieldset");
    const legend = document.createElement("legend");
    legend.textContent = `${question.position}. ${question.prompt} (${question.points} ball)`;
    fieldset.append(legend);

    let responseInput;
    if (question.question_type === "short_answer") {
      responseInput = document.createElement("textarea");
      responseInput.maxLength = 5000;
      responseInput.rows = 4;
      responseInput.setAttribute("aria-label", `Javob: ${question.prompt}`);
      fieldset.append(responseInput);
    } else {
      question.choices.forEach((choice) => {
        const label = document.createElement("label");
        const input = document.createElement("input");
        input.type = question.question_type === "single_choice" ? "radio" : "checkbox";
        input.name = `question-${question.id}`;
        input.value = choice.id;
        label.append(input, document.createTextNode(` ${choice.text}`));
        fieldset.append(label, document.createElement("br"));
      });
    }

    const saveButton = document.createElement("button");
    saveButton.type = "button";
    saveButton.textContent = "Javobni saqlash";
    saveButton.addEventListener("click", () => saveQuestion(element, question, saveButton));
    element.addEventListener("input", () => {
      element.dataset.saved = "false";
      saveButton.disabled = false;
    });
    element.addEventListener("change", () => {
      element.dataset.saved = "false";
      saveButton.disabled = false;
    });

    element.append(fieldset, saveButton);
    element._responseInput = responseInput;
    return element;
  }

  function collectAnswer(element, question) {
    return {
      question_id: question.id,
      selected_choice_ids: Array.from(element.querySelectorAll("input:checked"), (input) =>
        Number(input.value),
      ),
      response_text: element._responseInput ? element._responseInput.value : "",
    };
  }

  function restoreAnswers(savedAnswers) {
    const byQuestion = new Map(savedAnswers.map((answer) => [answer.question_id, answer]));
    questions.querySelectorAll("[data-question-id]").forEach((element) => {
      const answer = byQuestion.get(Number(element.dataset.questionId));
      if (!answer) return;
      const selected = new Set(answer.selected_choice_ids);
      element.querySelectorAll("input").forEach((input) => {
        input.checked = selected.has(Number(input.value));
      });
      if (element._responseInput) element._responseInput.value = answer.response_text;
      element.dataset.saved = "true";
      element.querySelector("button").disabled = true;
    });
  }

  async function saveQuestion(element, question, button) {
    button.disabled = true;
    try {
      await api(`/api/v1/quizzes/attempts/${attempt.id}/answers/`, {
        method: "PUT",
        body: JSON.stringify(collectAnswer(element, question)),
      });
      element.dataset.saved = "true";
      showMessage("Javob saqlandi.");
    } catch (error) {
      button.disabled = false;
      showMessage(error.message);
    }
  }

  function renderQuiz() {
    questions.replaceChildren();
    quiz.questions.forEach((question) => {
      questions.append(questionAnswer(question));
    });
  }

  function updateTimer() {
    const remaining = Math.max(0, Math.ceil((Date.parse(attempt.deadline_at) - Date.now()) / 1000));
    const minutes = Math.floor(remaining / 60);
    const seconds = String(remaining % 60).padStart(2, "0");
    timer.textContent = `Qolgan vaqt: ${minutes}:${seconds}`;
    if (!remaining) {
      window.clearInterval(timerInterval);
      submitAttempt();
    }
  }

  async function beginAttempt() {
    startButton.disabled = true;
    try {
      attempt = await api(startUrl, { method: "POST" });
      if (!quiz) {
        quiz = await api(quizUrl);
        title.textContent = quiz.title;
        description.textContent = quiz.description;
      }
      questions.hidden = false;
      result.hidden = true;
      renderQuiz();
      const savedAnswers = await api(`/api/v1/quizzes/attempts/${attempt.id}/answers/`);
      restoreAnswers(savedAnswers);
      startButton.hidden = true;
      submitButton.hidden = false;
      timer.hidden = false;
      if (Date.now() < Date.parse(attempt.deadline_at)) {
        timerInterval = window.setInterval(updateTimer, 1000);
      }
      updateTimer();
      showMessage("Test boshlandi. Javoblaringizni saqlab boring.");
    } catch (error) {
      startButton.disabled = false;
      showMessage(error.message);
    }
  }

  async function showResult() {
    const data = await api(`/api/v1/quizzes/attempts/${attempt.id}/result/`);
    questions.hidden = true;
    submitButton.hidden = true;
    timer.hidden = true;
    result.hidden = false;
    const heading = document.createElement("h2");
    heading.textContent = `Natija: ${data.score} / ${data.max_score}`;
    const review = document.createElement("p");
    review.textContent = data.needs_review
      ? "Qisqa javoblaringiz ustoz tomonidan tekshiriladi."
      : "Test yakunlandi.";
    result.replaceChildren(heading, review);
    data.answers.forEach((answer) => {
      const item = document.createElement("p");
      item.textContent = `${answer.question_prompt}: ${answer.is_correct === null ? "Tekshiruvda" : answer.is_correct ? "To‘g‘ri" : "Noto‘g‘ri"}`;
      result.append(item);
    });
    showMessage("");
  }

  async function submitAttempt() {
    if (submitting || !attempt) return;
    submitting = true;
    submitButton.disabled = true;
    window.clearInterval(timerInterval);
    try {
      if (Date.now() < Date.parse(attempt.deadline_at)) {
        for (const question of quiz.questions) {
          const element = questions.querySelector(`[data-question-id="${question.id}"]`);
          if (element.dataset.saved !== "true") {
            await api(`/api/v1/quizzes/attempts/${attempt.id}/answers/`, {
              method: "PUT",
              body: JSON.stringify(collectAnswer(element, question)),
            });
          }
        }
      }
      attempt = await api(`/api/v1/quizzes/attempts/${attempt.id}/submit/`, {
        method: "POST",
      });
      await showResult();
      const state = await api(stateUrl);
      if (state.can_start) {
        startButton.hidden = false;
        startButton.disabled = false;
        startButton.textContent = "Yangi urinish";
      }
    } catch (error) {
      submitting = false;
      submitButton.disabled = false;
      showMessage(error.message);
    }
  }

  startButton.addEventListener("click", beginAttempt);
  submitButton.addEventListener("click", submitAttempt);

  async function loadQuiz() {
    try {
      const state = await api(stateUrl);
      if (competitionId) {
        title.textContent = app.dataset.competitionTitle;
        description.textContent = app.dataset.competitionDescription;
        if (state.latest_attempt?.status === "in_progress") {
          await beginAttempt();
        } else if (state.latest_attempt) {
          attempt = state.latest_attempt;
          await showResult();
          if (state.can_start) {
            startButton.textContent = "Yangi urinish";
            startButton.disabled = false;
          } else {
            startButton.hidden = true;
          }
        } else if (state.can_start) {
          startButton.disabled = false;
        } else {
          startButton.hidden = true;
          showMessage("Hozircha musobaqada yangi urinish boshlash mumkin emas.");
        }
        return;
      }

      quiz = await api(quizUrl);
      title.textContent = quiz.title;
      description.textContent = quiz.description;
      startButton.disabled = !state.can_start;
      if (state.latest_attempt?.status === "in_progress") {
        await beginAttempt();
      } else if (state.latest_attempt) {
        attempt = state.latest_attempt;
        await showResult();
        if (state.can_start) {
          startButton.textContent = "Yangi urinish";
        } else {
          startButton.hidden = true;
        }
      } else if (competitionId && !state.can_start) {
        startButton.hidden = true;
        showMessage("Hozircha musobaqada yangi urinish boshlash mumkin emas.");
      }
    } catch (error) {
      startButton.disabled = true;
      showMessage(error.message);
    }
  }

  loadQuiz();
})();
