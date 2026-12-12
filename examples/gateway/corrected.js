export async function route(request, local, cloud) {
  try {
    return await local(request.prompt);
  } catch (error) {
    if (error?.code !== 'TIMEOUT' || request.private !== false) throw error;
    return cloud(request.prompt);
  }
}
