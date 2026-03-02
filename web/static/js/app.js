/**
 * 영상 제작 자동화 — 프론트엔드 로직
 * 2단계 플로우: 설정 → 대본 리뷰 → 파이프라인 실행
 * EventSource SSE, 진행률 업데이트, 예상 시간 표시
 */

(function () {
    "use strict";

    // ====== Shutdown ======
    var btnShutdown = document.getElementById("btn-shutdown");
    btnShutdown.addEventListener("click", function () {
        if (!confirm("앱을 종료하시겠습니까?")) return;
        fetch("/api/shutdown", { method: "POST" }).catch(function () {});
        document.body.innerHTML = '<div style="display:flex;align-items:center;justify-content:center;height:100vh;color:#8b8fa3;font-size:1.1rem;">앱이 종료되었습니다. 이 탭을 닫아주세요.</div>';
    });

    // ====== Settings Modal ======
    var settingsModal = document.getElementById("settings-modal");
    var btnSettings = document.getElementById("btn-settings");
    var btnSettingsClose = document.getElementById("btn-settings-close");
    var btnSettingsSave = document.getElementById("btn-settings-save");
    var setGeminiKey = document.getElementById("set-gemini-key");
    var setPexelsKey = document.getElementById("set-pexels-key");
    var setGcloudPath = document.getElementById("set-gcloud-path");

    function openSettingsModal() {
        fetch("/api/settings")
            .then(function (r) { return r.json(); })
            .then(function (data) {
                setGeminiKey.value = data.GEMINI_API_KEY || "";
                setPexelsKey.value = data.PEXELS_API_KEY || "";
                setGcloudPath.value = data.GOOGLE_APPLICATION_CREDENTIALS || "";
                settingsModal.style.display = "";
            });
    }

    function closeSettingsModal() {
        settingsModal.style.display = "none";
    }

    btnSettings.addEventListener("click", openSettingsModal);
    btnSettingsClose.addEventListener("click", closeSettingsModal);
    settingsModal.addEventListener("click", function (e) {
        if (e.target === settingsModal) closeSettingsModal();
    });

    btnSettingsSave.addEventListener("click", function () {
        btnSettingsSave.disabled = true;
        btnSettingsSave.textContent = "저장 중...";
        var payload = {
            GEMINI_API_KEY: setGeminiKey.value.trim(),
            PEXELS_API_KEY: setPexelsKey.value.trim(),
            GOOGLE_APPLICATION_CREDENTIALS: setGcloudPath.value.trim()
        };
        fetch("/api/settings", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payload)
        })
            .then(function (r) { return r.json(); })
            .then(function () {
                closeSettingsModal();
            })
            .catch(function (err) {
                alert("설정 저장 실패: " + err.message);
            })
            .finally(function () {
                btnSettingsSave.disabled = false;
                btnSettingsSave.textContent = "저장";
            });
    });

    // 첫 실행 시 필수 키 미설정이면 자동으로 설정 모달 표시
    fetch("/api/settings/status")
        .then(function (r) { return r.json(); })
        .then(function (data) {
            if (!data.all_required_set) {
                openSettingsModal();
            }
        })
        .catch(function () {});

    // DOM refs — sections
    var sectionForm = document.getElementById("section-form");
    var sectionReview = document.getElementById("section-review");
    var sectionProgress = document.getElementById("section-progress");
    var sectionResult = document.getElementById("section-result");

    // DOM refs — form
    var form = document.getElementById("pipeline-form");
    var btnPrepare = document.getElementById("btn-prepare");

    // DOM refs — review
    var scriptEditor = document.getElementById("script-editor");
    var reviewCharCount = document.getElementById("review-char-count");
    var reviewCharLive = document.getElementById("review-char-live");
    var btnBackToForm = document.getElementById("btn-back-to-form");
    var btnStartPipeline = document.getElementById("btn-start-pipeline");

    // DOM refs — progress
    var logOutput = document.getElementById("log-output");
    var logContainer = document.getElementById("log-container");
    var elapsedTimeEl = document.getElementById("elapsed-time");
    var remainingTimeEl = document.getElementById("remaining-time");

    // DOM refs — result
    var btnBack = document.getElementById("btn-back");

    // Source type toggle
    var sourceRadios = document.querySelectorAll('input[name="source_type"]');
    var sourceAi = document.getElementById("source-ai");
    var sourceFile = document.getElementById("source-file");

    sourceRadios.forEach(function (radio) {
        radio.addEventListener("change", function () {
            if (this.value === "ai") {
                sourceAi.style.display = "";
                sourceFile.style.display = "none";
            } else {
                sourceAi.style.display = "none";
                sourceFile.style.display = "";
            }
        });
    });

    // Speed slider label
    var speedSlider = document.getElementById("speed");
    var speedVal = document.getElementById("speed-val");
    speedSlider.addEventListener("input", function () {
        var v = parseFloat(this.value);
        speedVal.textContent = v === 0 ? "자동" : v.toFixed(1) + "x";
    });

    // BGM volume slider label
    var bgmVolSlider = document.getElementById("bgm_volume");
    var bgmVolVal = document.getElementById("bgm-vol-val");
    bgmVolSlider.addEventListener("input", function () {
        bgmVolVal.textContent = parseFloat(this.value).toFixed(2);
    });

    // Character mode toggle — show/hide PIP position selector
    var characterModeRadios = document.querySelectorAll('input[name="character_mode"]');
    var pipPositionGroup = document.getElementById("pip-position-group");

    characterModeRadios.forEach(function (radio) {
        radio.addEventListener("change", function () {
            pipPositionGroup.style.display = this.value === "pip" ? "" : "none";
        });
    });

    // Voice mode toggle — show/hide single voice dropdown
    var voiceModeRadios = document.querySelectorAll('input[name="voice_mode"]');
    var singleVoiceRow = document.getElementById("single-voice-row");

    voiceModeRadios.forEach(function (radio) {
        radio.addEventListener("change", function () {
            singleVoiceRow.style.display = this.value === "single" ? "" : "none";
        });
    });

    // Background source toggle — hide style/mood selectors when using Pexels video
    var bgSourceRadios = document.querySelectorAll('input[name="bg_source"]');

    bgSourceRadios.forEach(function (radio) {
        radio.addEventListener("change", function () {
            var isPexels = this.value === "pexels_video";
            var styleSelect = document.getElementById("style");
            if (styleSelect) {
                styleSelect.closest(".form-group").style.opacity = isPexels ? "0.5" : "1";
            }
        });
    });

    // Script editor char counter
    scriptEditor.addEventListener("input", function () {
        reviewCharLive.textContent = this.value.length + "자";
    });

    // ====== Section switching ======
    function showSection(section) {
        sectionForm.style.display = "none";
        sectionReview.style.display = "none";
        sectionProgress.style.display = "none";
        sectionResult.style.display = "none";
        section.style.display = "";
    }

    // ====== Phase 1: Prepare Script ======
    form.addEventListener("submit", function (e) {
        e.preventDefault();
        btnPrepare.disabled = true;
        btnPrepare.textContent = "대본 준비 중...";

        var formData = new FormData(form);

        fetch("/api/prepare-script", {
            method: "POST",
            body: formData,
        })
            .then(function (res) {
                if (!res.ok) {
                    return res.json().then(function (data) {
                        throw new Error(data.error || "요청 실패");
                    });
                }
                return res.json();
            })
            .then(function (data) {
                // 대본 리뷰 화면으로 전환
                scriptEditor.value = data.script_text;
                reviewCharCount.textContent = data.char_count + "자 생성됨";
                reviewCharLive.textContent = data.script_text.length + "자";
                showSection(sectionReview);
            })
            .catch(function (err) {
                alert(err.message);
            })
            .finally(function () {
                btnPrepare.disabled = false;
                btnPrepare.textContent = "대본 준비";
            });
    });

    // Back to form
    btnBackToForm.addEventListener("click", function () {
        showSection(sectionForm);
    });

    // ====== Phase 2: Start Pipeline ======
    btnStartPipeline.addEventListener("click", function () {
        var scriptText = scriptEditor.value.trim();
        if (!scriptText) {
            alert("대본 내용이 비어있습니다.");
            return;
        }

        btnStartPipeline.disabled = true;
        btnStartPipeline.textContent = "시작 중...";

        // 폼 설정값 + 대본 텍스트를 함께 전송
        var formData = new FormData(form);
        formData.set("script_text", scriptText);

        fetch("/api/run", {
            method: "POST",
            body: formData,
        })
            .then(function (res) {
                if (!res.ok) {
                    return res.json().then(function (data) {
                        throw new Error(data.error || "요청 실패");
                    });
                }
                return res.json();
            })
            .then(function (data) {
                var jobId = data.job_id;
                resetSteps();
                startElapsedTimer();
                showSection(sectionProgress);
                connectSSE(jobId);
            })
            .catch(function (err) {
                alert(err.message);
            })
            .finally(function () {
                btnStartPipeline.disabled = false;
                btnStartPipeline.textContent = "파이프라인 시작";
            });
    });

    // ====== Progress ======
    var activeStep = -1;
    var elapsedInterval = null;
    var pipelineStartTime = 0;

    function resetSteps() {
        document.querySelectorAll(".step-item").forEach(function (el) {
            el.className = "step-item waiting";
            el.querySelector(".step-status").textContent = "대기";
            el.querySelector(".step-bar-fill").style.width = "0";
        });
        logOutput.textContent = "";
        elapsedTimeEl.textContent = "경과: 0:00";
        remainingTimeEl.textContent = "예상 남은 시간: 계산 중...";
        activeStep = -1;
    }

    function startElapsedTimer() {
        pipelineStartTime = Date.now();
        if (elapsedInterval) clearInterval(elapsedInterval);
        elapsedInterval = setInterval(function () {
            var elapsed = Math.floor((Date.now() - pipelineStartTime) / 1000);
            var min = Math.floor(elapsed / 60);
            var sec = elapsed % 60;
            elapsedTimeEl.textContent = "경과: " + min + ":" + (sec < 10 ? "0" : "") + sec;
        }, 1000);
    }

    function stopElapsedTimer() {
        if (elapsedInterval) {
            clearInterval(elapsedInterval);
            elapsedInterval = null;
        }
    }

    function formatTime(seconds) {
        seconds = Math.max(0, Math.round(seconds));
        if (seconds < 60) return "약 " + seconds + "초";
        var min = Math.floor(seconds / 60);
        var sec = seconds % 60;
        if (sec === 0) return "약 " + min + "분";
        return "약 " + min + "분 " + sec + "초";
    }

    function setStepState(stepNum, state, statusText) {
        var el = document.querySelector('.step-item[data-step="' + stepNum + '"]');
        if (!el) return;
        el.className = "step-item " + state;
        el.querySelector(".step-status").textContent = statusText || state;
    }

    function appendLog(level, message) {
        var span = document.createElement("span");
        if (level === "ERROR") {
            span.className = "log-error";
        } else if (level === "WARNING") {
            span.className = "log-warning";
        } else {
            span.className = "log-info";
        }
        span.textContent = message + "\n";
        logOutput.appendChild(span);
        logContainer.scrollTop = logContainer.scrollHeight;
    }

    // SSE connection
    function connectSSE(jobId) {
        var es = new EventSource("/api/progress/" + jobId);

        es.addEventListener("step_start", function (e) {
            var data = JSON.parse(e.data);
            activeStep = data.step;
            setStepState(data.step, "running", "진행 중...");
            appendLog("INFO", ">>> Step " + data.step + ": " + data.name + " 시작");
        });

        es.addEventListener("step_complete", function (e) {
            var data = JSON.parse(e.data);
            setStepState(data.step, "done", "완료");
        });

        es.addEventListener("log", function (e) {
            var data = JSON.parse(e.data);
            appendLog(data.level, data.message);
        });

        es.addEventListener("estimate", function (e) {
            var data = JSON.parse(e.data);
            var remaining = data.remaining_seconds;
            if (remaining <= 0) {
                remainingTimeEl.textContent = "완료!";
            } else {
                remainingTimeEl.textContent = "예상 남은 시간: " + formatTime(remaining);
            }
        });

        es.addEventListener("pipeline_complete", function (e) {
            var data = JSON.parse(e.data);
            es.close();
            stopElapsedTimer();
            showResult(data);
        });

        es.addEventListener("pipeline_error", function (e) {
            var data = JSON.parse(e.data);
            es.close();
            stopElapsedTimer();

            if (activeStep >= 0) {
                setStepState(activeStep, "error", "오류");
            }
            appendLog("ERROR", "파이프라인 오류: " + data.error);
            if (data.traceback) {
                appendLog("ERROR", data.traceback);
            }
            remainingTimeEl.textContent = "오류 발생";
        });

        es.onerror = function () {
            appendLog("WARNING", "SSE 연결 재시도 중...");
        };
    }

    // ====== Result ======
    function showResult(data) {
        showSection(sectionResult);

        var summary = document.getElementById("result-summary");
        var html = "<p>파이프라인이 성공적으로 완료되었습니다.</p>";
        html += '<div style="margin-top:0.75rem">';
        if (data.total_time) {
            html += '<span class="stat">소요 시간: ' + data.total_time + '초</span>';
        }
        if (data.duration_seconds) {
            html += '<span class="stat">영상 길이: ' + data.duration_seconds.toFixed(1) + '초</span>';
        }
        if (data.file_size_mb) {
            html += '<span class="stat">파일 크기: ' + data.file_size_mb.toFixed(1) + ' MB</span>';
        }
        html += "</div>";
        summary.innerHTML = html;

        // Video player
        var videoCard = document.getElementById("video-card");
        var player = document.getElementById("video-player");
        var dlVideo = document.getElementById("download-video");

        if (data.output_file) {
            var relPath = extractOutputRelPath(data.output_file);
            var videoUrl = "/output/" + relPath;
            videoCard.style.display = "";
            player.src = videoUrl;
            dlVideo.href = videoUrl;
        }

        // Thumbnail
        var thumbCard = document.getElementById("thumb-card");
        var thumbPreview = document.getElementById("thumb-preview");
        var dlThumb = document.getElementById("download-thumb");

        if (data.thumbnail_file) {
            var thumbRelPath = extractOutputRelPath(data.thumbnail_file);
            var thumbUrl = "/output/" + thumbRelPath;
            thumbCard.style.display = "";
            thumbPreview.src = thumbUrl;
            dlThumb.style.display = "";
            dlThumb.href = thumbUrl;
        }
    }

    function extractOutputRelPath(absPath) {
        var marker = "/output/";
        var idx = absPath.indexOf(marker);
        if (idx >= 0) {
            return absPath.substring(idx + marker.length);
        }
        var parts = absPath.replace(/\\/g, "/").split("/");
        return parts[parts.length - 1];
    }

    // Back button
    btnBack.addEventListener("click", function () {
        // Reset result UI
        document.getElementById("video-card").style.display = "none";
        document.getElementById("thumb-card").style.display = "none";
        document.getElementById("download-thumb").style.display = "none";
        showSection(sectionForm);
    });
})();
