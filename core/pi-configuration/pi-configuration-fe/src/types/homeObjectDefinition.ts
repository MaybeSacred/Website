export type MapSymbol =
  | { type: 'square' | 'circle' | 'star'; color: string }
  | { type: 'image'; image: string }

export interface HomeObjectDefinition {
  id: string
  name: string
  description: string | null
  descriptive_image: string | null
  urls: string[]
  symbol: MapSymbol | null
  metadata: { created_date: string; last_updated_date: string }
}
