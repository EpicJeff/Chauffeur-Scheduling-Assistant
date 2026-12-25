// Resolve through the page's import map before handing a URL to a worker.
export function versioned(spec, from = import.meta.url) {
    const plain = new URL(spec, from).href;
    try { return import.meta.resolve ? import.meta.resolve(plain) : plain; } catch { return plain; }
}
