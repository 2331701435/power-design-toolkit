/** Core circuit drawings render as inert images, never as trusted page HTML. */
export function schematicImageSource(source) {
  if (typeof source !== 'string' || source.length > 1024 * 1024 || /<!DOCTYPE|<!ENTITY/i.test(source)) throw new Error('原理图格式无效。');
  const document = new DOMParser().parseFromString(source, 'image/svg+xml');
  const svg = document.documentElement;
  if (svg.localName !== 'svg' || svg.namespaceURI !== 'http://www.w3.org/2000/svg' || document.querySelector('parsererror')) throw new Error('原理图 SVG 无法解析。');
  const elements = new Set(['svg', 'g', 'path', 'line', 'rect', 'circle', 'ellipse', 'polyline', 'polygon', 'text', 'tspan', 'title', 'desc']);
  const attributes = new Set(['xmlns', 'viewBox', 'width', 'height', 'x', 'y', 'x1', 'y1', 'x2', 'y2', 'cx', 'cy', 'r', 'rx', 'ry', 'd', 'points', 'transform', 'stroke', 'stroke-width', 'stroke-linecap', 'stroke-linejoin', 'fill', 'fill-rule', 'color', 'opacity', 'font-family', 'font-size', 'font-weight', 'text-anchor', 'role', 'aria-label']);
  for (const node of [svg, ...svg.querySelectorAll('*')]) {
    if (node.namespaceURI !== 'http://www.w3.org/2000/svg' || !elements.has(node.localName)) { node.remove(); continue; }
    for (const attr of [...node.attributes]) {
      // No href, external resources, styles, script handlers or embedded HTML.
      if (!attributes.has(attr.name) || /url\s*\(|javascript:|data:/i.test(attr.value)) node.removeAttributeNode(attr);
    }
  }
  const text = new XMLSerializer().serializeToString(svg);
  const bytes = new TextEncoder().encode(text);
  let binary = '';
  for (let offset = 0; offset < bytes.length; offset += 16384) binary += String.fromCharCode(...bytes.subarray(offset, offset + 16384));
  return `data:image/svg+xml;base64,${btoa(binary)}`;
}
