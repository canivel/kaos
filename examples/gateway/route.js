export async function route(request, local, cloud) {
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      return await local(request.prompt);
    } catch (error) {
      if (error?.code !== 'TIMEOUT' || (attempt === 1 && request.private !== false)) throw error;
    }
  }
  return cloud(request.prompt);
}
