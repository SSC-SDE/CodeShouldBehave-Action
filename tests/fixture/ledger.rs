pub fn reserve(items: u32) -> Result<u32, Empty> {
    if items == 0 {
        return Err(Empty);
    }
    Ok(items.min(16))
}

pub struct Empty;
