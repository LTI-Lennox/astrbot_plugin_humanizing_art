export async function referencePhoto(file: File): Promise<string> {
  if (!['image/jpeg','image/png','image/webp'].includes(file.type) || file.size > 20*1024*1024) {
    throw new Error('请选择 20 MB 以下的 JPEG、PNG 或 WebP 图片')
  }
  const bitmap = await createImageBitmap(file)
  try {
    const scale = Math.min(1,1024/Math.max(bitmap.width,bitmap.height))
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1,Math.round(bitmap.width*scale))
    canvas.height = Math.max(1,Math.round(bitmap.height*scale))
    const context = canvas.getContext('2d')
    if (!context) throw new Error('浏览器无法处理参考图')
    context.fillStyle = 'white'
    context.fillRect(0,0,canvas.width,canvas.height)
    context.drawImage(bitmap,0,0,canvas.width,canvas.height)
    return canvas.toDataURL('image/jpeg',0.86).split(',')[1]
  } finally { bitmap.close() }
}
