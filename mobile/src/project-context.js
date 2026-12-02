/** Resolve project ownership from the stored request, not the currently open card. */
export function moduleForRequest(catalog, request, preferredId) {
  const modules = catalog?.modules || [];
  if (!request || typeof request.action !== 'string') return undefined;
  const preferred = modules.find((module) => module.id === preferredId);
  if (request.action === 'cli') {
    const direct = (module) => module?.cli?.command === request.command;
    const example = (module) => module?.examples?.some((item) => item.request?.action === 'cli' && item.request.command === request.command);
    if (direct(preferred)) return preferred;
    return modules.find(direct) || (example(preferred) ? preferred : modules.find(example));
  }
  const supports = (module) => module?.actions?.includes(request.action);
  return supports(preferred) ? preferred : modules.find(supports);
}

export function isPowerStageInput(params) {
  return typeof params?.topology === 'string' && /^T\d{2}$/i.test(params.topology);
}
