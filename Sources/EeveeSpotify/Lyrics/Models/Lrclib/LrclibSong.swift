import Foundation

struct LrclibSong: Decodable {
    var name: String
    /// The record's artist credit and duration, decoded so a returned
    /// record can be verified against the query before its lyrics are
    /// served (see LrclibLyricsRepository.getRecord). Optional only
    /// because a mirror that omits them must fail verification, not
    /// decoding.
    var artistName: String?
    var duration: Double?
    var plainLyrics: String?
    var syncedLyrics: String?
    /// Optional: LRCLIB omits the key on some records, and a required field
    /// made those records fail decoding (logged as "Decode error ... keyNotFound
    /// instrumental") instead of being served. Absent means not instrumental.
    var instrumental: Bool?
    /// Whether the record carries per-word timings. They are not in
    /// `syncedLyrics` (always line-level LRC) but in the Lyricsfile
    /// below. Optional because older mirrors may not serve the fields.
    var hasWordSync: Bool?
    /// The record's Lyricsfile: a YAML document whose lines carry
    /// start/end times and per-word start times.
    var lyricsfile: String?
}