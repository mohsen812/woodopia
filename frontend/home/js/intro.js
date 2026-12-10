(() => {
    const welcomeMessage = "خوش آمدید،لطفا برای ورود به  φ روی دکمه ی زیر کلیک کنید";
    const taglineMessage = "ما اینجا در FEE با افتخار میزبان هنرمندان،طراحان،سازندگان و متخصصان ایرانی هستیم";

    const intro = document.getElementById("intro");
    const welcomeNode = document.getElementById("welcome-text");
    const taglineNode = document.getElementById("welcome-tagline");
    const enterButton = document.getElementById("enter-button");

    if (!intro || !welcomeNode || !taglineNode || !enterButton) return;

    const reducedMotion = window.matchMedia(
        "(prefers-reduced-motion: reduce)"
    ).matches;

    let isNavigating = false;

    const revealButton = () => {
        enterButton.classList.add("is-visible");
    };

    const getCharacters = (value) => {
        if (typeof Intl !== "undefined" && Intl.Segmenter) {
            const segmenter = new Intl.Segmenter("fa", {
                granularity: "grapheme"
            });
            return Array.from(segmenter.segment(value), item => item.segment);
        }
        return Array.from(value);
    };

    const typeText = (node, value, delay, onComplete) => {
        const characters = getCharacters(value);
        let index = 0;
        node.textContent = "";

        const typeNext = () => {
            if (index >= characters.length) {
                if (onComplete) onComplete();
                return;
            }
            node.textContent += characters[index];
            index += 1;
            window.setTimeout(typeNext, delay);
        };

        typeNext();
    };

    const playEntrySound = () => {
        try {
            const AudioContextClass =
                window.AudioContext || window.webkitAudioContext;
            if (!AudioContextClass) return;

            const audio = new AudioContextClass();
            const now = audio.currentTime;

            [523.25, 783.99].forEach((frequency, index) => {
                const start = now + index * 0.11;
                const oscillator = audio.createOscillator();
                const gain = audio.createGain();

                oscillator.type = "sine";
                oscillator.frequency.setValueAtTime(frequency, start);
                gain.gain.setValueAtTime(0.0001, start);
                gain.gain.exponentialRampToValueAtTime(0.025, start + 0.025);
                gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.25);

                oscillator.connect(gain);
                gain.connect(audio.destination);
                oscillator.start(start);
                oscillator.stop(start + 0.27);
            });

            window.setTimeout(() => audio.close(), 700);
        } catch (_) {
            // Audio is optional.
        }
    };

    if (reducedMotion) {
        welcomeNode.textContent = welcomeMessage;
        taglineNode.textContent = taglineMessage;
        revealButton();
    } else {
        welcomeNode.textContent = "";
        taglineNode.textContent = "";

        window.setTimeout(() => {
            typeText(welcomeNode, welcomeMessage, 36, () => {
                window.setTimeout(() => {
                    typeText(taglineNode, taglineMessage, 27, revealButton);
                }, 320);
            });
        }, 700);
    }

    enterButton.addEventListener("click", (event) => {
        if (
            event.button !== 0 ||
            event.metaKey ||
            event.ctrlKey ||
            event.shiftKey ||
            event.altKey
        ) {
            return;
        }

        event.preventDefault();

        if (isNavigating) return;
        isNavigating = true;

        playEntrySound();

        try {
            sessionStorage.setItem("feenetIntroTransition", "1");
        } catch (_) {
            // The transition still works if session storage is unavailable.
        }

        intro.classList.add("is-exiting");

        window.setTimeout(() => {
            window.location.assign(enterButton.href);
        }, reducedMotion ? 80 : 760);
    });
})();
