export type OcrBackend = 'portable' | 'apple' | 'apple-easyocr'

export interface Library {
  id: string
  name: string
  creation_date: string
}

export interface LibraryDocument {
  id: string
  library_id: string
  name: string
  creation_date: string
  description: string | null
  ocr_text: string | null
  has_image: boolean
}

export interface LibraryDetail extends Library {
  documents: LibraryDocument[]
}

export interface OcrPageResult {
  source_image?: {
    media_type: string
    encoding: string
    data: string
    width: number
    height: number
  }
  rotation: number
  width: number
  height: number
  sections: {
    confidence?: number
    polygon: [number, number][]
    image: {
      media_type: string
      encoding: string
      data: string
      width: number
      height: number
    }
    text: string
  }[]
  text: string
}

export interface ImagePreviewResult {
  ocr_text: string
  detection: OcrPageResult
}
