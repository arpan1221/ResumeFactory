// Content script: returns the current page's HTML when asked.
// Injected on demand via chrome.scripting.executeScript; lives as a file
// so we can also load it declaratively later if we add JD-site detection.

(() => document.documentElement.outerHTML)();
