# Read the Football.TXT files of a folder with the parser of OpenFootball
# (gem fbtok) and write their matches as JSON (decision 49).
#
# The output has one key for each file (its path relative to the folder),
# with the list of its matches:
#   {"ghana/2017_gh1.txt": [{"date": "2017-02-12", "team1": "...",
#     "team2": "...", "score": [1, 0], "status": null}, ...]}
# A file that the parser cannot read has the value {"error": "..."}.
#
# Usage: ruby scripts/football_txt_to_json.rb FOLDER OUTPUT.json
require 'json'
require 'fbtok'

folder, output = ARGV
abort 'Usage: ruby scripts/football_txt_to_json.rb FOLDER OUTPUT.json' unless folder && output

# The parser writes debug lines to stdout: keep them out of the log.
$stdout = File.open(File::NULL, 'w')

result = {}
Dir.glob(File.join(folder, '**', '*.txt')).sort.each do |path|
  key = path.delete_prefix(File.join(folder, ''))
  begin
    matches = Fbtxt::Document.new(File.read(path, encoding: 'UTF-8')).matches
    result[key] = matches.map do |m|
      score = m.score && (m.score.ft || m.score.reported || m.score.et)
      { 'date' => m.date&.to_s, 'team1' => m.team1, 'team2' => m.team2,
        'score' => score, 'status' => m.status }
    end
  rescue StandardError => e
    result[key] = { 'error' => e.message[0, 200] }
  end
end

File.write(output, JSON.pretty_generate(result))
warn "Read #{result.size} file(s) from #{folder}"
