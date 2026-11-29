export interface PlantTowerSection {
  plant_slots: { plants: string[] }[]
  color?: string | null
}

export interface PlantTower {
  id: string
  parent_home_object: string
  sections: PlantTowerSection[]
  metadata: { created_date: string; last_updated_date: string }
}
