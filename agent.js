/* Small deterministic command router: no network or LLM required. */
(function (root) {
    'use strict';
    function classify(raw, lang = 'en-IN', now = new Date(), online = true) {
        const cleaned = String(raw).trim().replace(/^(?:hey\s+)?(?:jarvis|जार्विस|जारविस)[\s,.:!]*/iu, '').trim().replace(/[.!?।]+$/, '').trim();
        const t = cleaned.toLowerCase();
        const l = lang === 'mr-IN' ? 2 : lang === 'hi-IN' ? 1 : 0;
        const pick = (...values) => values[l];
        const say = (reply, face = 'Speaking') => ({ type: 'basic', reply, face });
        const act = (action, value) => ({ type: 'action', action, value });
        if (!t) return say(pick('Yes, how can I help?', 'हाँ, मैं आपकी क्या मदद करूँ?', 'हो, मी काय मदत करू?'));
        // Controls must precede play requests, so "play music" and "play again" are distinct.
        const groups = {
            pause: ['pause', 'pause music', 'pause song', 'गाना रोक दो', 'गाणं थांबव', 'गाणे थांबव'],
            resume: ['resume', 'resume music', 'continue music', 'play again', 'गाना चालू करो', 'गाणं पुन्हा चालू कर'],
            stop: ['stop', 'stop music', 'stop song', 'गाना बंद करो', 'गाणं बंद कर'],
            next: ['next', 'next song', 'skip song', 'skip', 'अगला गाना', 'पुढचं गाणं', 'पुढचे गाणे'],
            previous: ['previous', 'previous song', 'पिछला गाना', 'मागचं गाणं'],
            replay: ['repeat this song', 'replay', 'restart song'],
            mute: ['mute', 'mute music'], unmute: ['unmute', 'unmute music'],
            louder: ['volume up', 'increase volume', 'आवाज वाढव', 'आवाज बढ़ाओ'],
            quieter: ['volume down', 'decrease volume', 'आवाज कमी कर', 'आवाज कम करो'],
            ads: ['skip ad', 'skip ads', 'skip advertisement'],
            playing: ['now playing', 'what song is playing', 'which song is playing'],
            clear: ['clear queue'], queue: ['show queue']
        };
        for (const [action, values] of Object.entries(groups)) if (values.includes(t)) return act(action);
        let m = cleaned.match(/^add\s+(.+?)\s+to\s+(?:the\s+)?queue$/i) || cleaned.match(/^queue\s+(.+)$/i);
        if (m) return act('add', m[1]);
        m = t.match(/^(?:set\s+)?(?:music\s+)?volume(?:\s+to)?\s+(\d+)\s*(?:percent|%)?$/);
        if (m) return act('volume', Math.max(0, Math.min(100, +m[1])));
        m = t.match(/^repeat\s+(on|one|all|off)$/); if (m) return act('repeat', m[1] === 'on' ? 'one' : m[1]);
        m = t.match(/^shuffle(?:\s+(on|off|music))?$/); if (m) return act('shuffle', m[1] !== 'off');
        if (['play', 'play music', 'play a song', 'play song'].includes(t)) return say(pick('Which song should I play?', 'कौन सा गाना बजाऊँ?', 'कोणतं गाणं लावू?'));
        m = cleaned.match(/^play\s+(?:me\s+)?(?:the\s+)?(?:song\s+|music\s+)?(.+)$/i);
        if (m) return act('play', m[1]);
        if (['play', 'play music', 'play a song', 'play song', 'गाना बजाओ', 'गाणं लाव', 'गाणे लाव'].includes(t))
            return say(pick('Which song should I play?', 'कौन सा गाना बजाऊँ?', 'कोणतं गाणं लावू?'));
        for (const phrase of ['गाना बजाओ', 'गाना चलाओ', 'गाणं लाव', 'गाणे लाव', 'गाणं वाजव', 'गाणे वाजव', 'gana bajao', 'gana lava', 'song laga', 'song lagao']) {
            if (t.startsWith(phrase + ' ') || t.endsWith(' ' + phrase)) {
                return act('play', cleaned.replace(new RegExp(phrase, 'i'), '').trim());
            }
        }
        const expressions = { Happy: ['happy', 'smile', 'show happy eyes', 'खुश हो', 'हस'], Sad: ['sad', 'show sad eyes', 'उदास हो', 'दुःखी हो'], Sleep: ['sleep', 'sleep mode', 'सो जाओ', 'झोप'], Surprised: ['surprise', 'surprised', 'show surprised eyes', 'आश्चर्य'], Ready: ['wake up', 'wake', 'जागो', 'उठ'] };
        for (const [name, words] of Object.entries(expressions)) if (words.includes(t)) return act('expression', name);
        if (/^(?:hi|hello|hey|good morning|good evening|namaste|नमस्ते|नमस्कार|हॅलो)$/.test(t)) return say(pick('Hello Atharva! How can I help?', 'नमस्ते अथर्व! मैं आपकी क्या मदद करूँ?', 'नमस्कार अथर्व! मी काय मदत करू?'));
        if (/^(?:who are you|what is your name|your name|तुम कौन हो|तुझं नाव काय|तू कोण आहेस)$/.test(t)) return say(pick('I am Jarvis, your personal assistant.', 'मैं जार्विस हूँ, आपका सहायक।', 'मी जार्विस, तुझा वैयक्तिक सहाय्यक आहे.'));
        if (/^(?:how are you|कैसे हो|कसे आहात|कसा आहेस)$/.test(t)) return say(pick('I am doing great!', 'मैं बढ़िया हूँ!', 'मी मस्त आहे!'), 'Happy');
        if (/^(?:thanks|thank you|धन्यवाद|आभारी आहे)$/.test(t)) return say(pick('You are welcome!', 'आपका स्वागत है!', 'काही हरकत नाही!'), 'Happy');
        if (/^(?:what(?: is|'s) the time|what time is it|time|tell me the time|समय क्या है|कितने बजे हैं|किती वाजले|वेळ सांग)$/.test(t)) return say(now.toLocaleTimeString(lang, { hour: 'numeric', minute: '2-digit' }));
        if (/^(?:what(?: is|'s) (?:the |today's )?date|date|today|what day is it|आज की तारीख|आज कौन सा दिन है|आज तारीख काय|आजचा दिवस|आज कोणता वार आहे)$/.test(t)) return say(now.toLocaleDateString(lang, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }));
        if (/^(?:joke|tell me a joke|चुटकुला सुनाओ|विनोद सांग)$/.test(t)) return say(pick('Why did the computer go to the doctor? It had a virus!', 'कंप्यूटर डॉक्टर के पास क्यों गया? उसे वायरस हो गया था!', 'कॉम्प्युटर डॉक्टरकडे का गेला? त्याला व्हायरस झाला होता!'), 'Happy');
        if (/^(?:tell me something|say something|random fact|कुछ बताओ|काहीतरी सांग)$/.test(t)) return say(pick('Did you know an octopus has three hearts?', 'क्या आप जानते हैं कि ऑक्टोपस के तीन दिल होते हैं?', 'तुला माहीत आहे का, ऑक्टोपसला तीन हृदये असतात?'));
        if (/^(?:internet|network status|are you online|are you connected|wifi status)$/.test(t)) return say(online ? pick('The cloud is connected.', 'क्लाउड जुड़ा है।', 'क्लाउड जोडलेला आहे.') : pick('Please connect to the internet.', 'कृपया इंटरनेट से जुड़ें।', 'कृपया इंटरनेटशी कनेक्ट करा.'));
        if (/^(?:help|what can you do|मदद करो|मदत कर)$/.test(t)) return say(pick('I can tell the time, date, jokes, calculate simple arithmetic, show expressions, and play online music. Advanced questions use Gemini.', 'मैं समय, तारीख, चुटकुले, आसान गणना और ऑनलाइन गाने बता सकता हूँ।', 'मी वेळ, तारीख, विनोद, साधी गणिते आणि ऑनलाइन गाणी देऊ शकतो.'));
        m = t.replace(/^(?:what is|calculate|solve)\s+/, '').match(/^(-?\d+(?:\.\d+)?)\s*(\+|minus|plus|times|multiplied by|divided by|[-−×*÷/])\s*(-?\d+(?:\.\d+)?)$/);
        if (m) { const a = +m[1], b = +m[3], op = m[2]; const value = ['+', 'plus'].includes(op) ? a + b : ['-', '−', 'minus'].includes(op) ? a - b : ['*', '×', 'times', 'multiplied by'].includes(op) ? a * b : a / b; return say(Number.isFinite(value) ? String(+value.toPrecision(12)) : pick('Cannot divide by zero.', 'शून्य से भाग नहीं कर सकते।', 'शून्याने भाग देता येत नाही.')); }
        return { type: 'advanced', text: cleaned };
    }
    const exports = { classify };
    if (typeof module !== 'undefined' && module.exports) module.exports = exports;
    else root.JarvisAgent = exports;
})(typeof globalThis !== 'undefined' ? globalThis : this);
